# SPDX-License-Identifier: Apache-2.0
"""The Base service: HTTP API, the review, Ask and report pages, and the
Processing worker in the background."""

from __future__ import annotations

import base64
import datetime as dt
import hmac
import ipaddress
import json
import logging
import os
import secrets
import threading
import uuid
from contextlib import asynccontextmanager
from dataclasses import dataclass
from pathlib import Path, PurePath

from pydantic import ValidationError
from fastapi import Body, FastAPI, File, Form, Request, UploadFile
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import HTMLResponse, JSONResponse, RedirectResponse, Response

from . import __version__, analysis, cloud_settings, graph, library, intake, report, review, search, sources, briefs, consolidate, hex_meetings, research, trust, preferences, challenges, calendar_context, assistants, pack, library_format
from .pairing import PairingError, PairingManager
from .templates import list_templates
from .adapters import LanguageModel, SpeechToText, TextToSpeech
from .clock import SystemClock
from .config import Config
from .spaces import UNSURE
from .models import ReviewAction
from .store import LibraryStore, Conflict, FileLibraryStore, NotFound, StoreError
from .ask import AskEngine, AskError
from .model_lock import ModelLock
from .worker import Worker

TOKEN_HEADER = "X-Onsaemiro-Token"
log = logging.getLogger(__name__)
PAGES = Path(__file__).parent / "pages"
PHONE_APP = PAGES / "app"
# The phone app's files: name -> media type. Only these are served.
PHONE_APP_FILES = {
    "app.js": "text/javascript",
    "app.css": "text/css",
    "sw.js": "text/javascript",
    "manifest.webmanifest": "application/manifest+json",
    "icon-180.png": "image/png",
    "icon-512.png": "image/png",
}
RAW_MEDIA_TYPES = {
    ".jpg": "image/jpeg",
    ".jpeg": "image/jpeg",
    ".png": "image/png",
    ".webp": "image/webp",
    ".gif": "image/gif",
    ".heic": "image/heic",
    ".heif": "image/heif",
    ".m4a": "audio/mp4",
    ".mp4": "audio/mp4",
    ".aac": "audio/aac",
    ".caf": "audio/x-caf",
    ".wav": "audio/wav",
    ".mp3": "audio/mpeg",
    ".ogg": "audio/ogg",
    ".webm": "audio/webm",
    ".flac": "audio/flac",
    ".txt": "text/plain; charset=utf-8",
}


@dataclass
class Services:
    config: Config
    store: LibraryStore
    llm: LanguageModel
    stt: SpeechToText
    tts: TextToSpeech
    clock: object
    model_lock: ModelLock
    background: bool
    worker: Worker
    asker: AskEngine
    cloud_llm: object = None
    pairing: PairingManager | None = None
    filing_llm: object = None


def create_app(
    config: Config,
    *,
    store: LibraryStore | None = None,
    llm: LanguageModel,
    stt: SpeechToText,
    tts: TextToSpeech,
    clock=None,
    background: bool = True,
    cloud_llm=None,
    filing_llm=None,
) -> FastAPI:
    clock = clock or SystemClock(config.tz)
    store = store or FileLibraryStore(config.library_dir, clock=clock)
    store.ensure_layout()
    preferences.apply_saved(config, stt)
    model_lock = ModelLock()

    def run_later(fn):
        if background:
            threading.Thread(target=fn, name="preload", daemon=True).start()
        else:
            fn()

    asker = AskEngine(store, llm, stt, tts, clock, config, model_lock, run_later, cloud_llm=cloud_llm)
    worker = Worker(store, llm, stt, clock, config, model_lock, asker.session_active, filing_llm=filing_llm)
    pairing = PairingManager(config.library_dir, clock)
    services = Services(config, store, llm, stt, tts, clock, model_lock, background, worker, asker, cloud_llm,
                        pairing, filing_llm)

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        stop = threading.Event()
        thread = None
        assistant_thread = None
        if background:
            thread = threading.Thread(target=worker.run_forever, args=(stop,), name="processing", daemon=True)
            thread.start()
            def assistant_loop():
                while not stop.is_set():
                    try:
                        assistants.run_due(store, clock, config.library_dir, asker)
                    except Exception:
                        log.exception("assistant scheduler step failed")
                    stop.wait(30)
            assistant_thread = threading.Thread(target=assistant_loop, name="assistants", daemon=True)
            assistant_thread.start()
        yield
        stop.set()
        if thread is not None:
            thread.join(timeout=5)
        if assistant_thread is not None:
            assistant_thread.join(timeout=5)

    app = FastAPI(title="Onsaemiro Base", version=__version__, lifespan=lifespan)
    app.state.services = services

    public_api = {"/api/health", "/api/pair/claim"}

    def is_main_token_only(path: str) -> bool:
        if path == "/api/export" or path.startswith("/api/cloud/"):
            return True
        if path.startswith("/api/devices") or path.startswith("/api/graph"):
            return True
        if path in ("/api/library/format", "/api/pair/start", "/api/pair/status", "/api/pair/cancel"):
            return True
        if path.startswith("/api/captures/") and path.endswith("/cloud-compare"):
            return True
        return False

    @app.middleware("http")
    async def require_token(request: Request, call_next):
        path = request.url.path
        if path.startswith("/api/") and path not in public_api:
            given = request.headers.get(TOKEN_HEADER, "")
            main_ok = hmac.compare_digest(given.encode(), config.token.encode())
            if not main_ok and not pairing.authenticate(given):
                return JSONResponse({"error": "missing or wrong token"}, status_code=401)
            if not main_ok and is_main_token_only(path):
                return JSONResponse(
                    {"error": "This endpoint requires the main Onsaemiro token on the Mac."},
                    status_code=403,
                )
        return await call_next(request)

    def request_ip(request: Request) -> str:
        peer = request.headers.get("x-onsaemiro-peer", "").strip()
        if peer:
            try:
                return str(ipaddress.ip_address(peer))
            except ValueError:
                pass
        return request.client.host if request.client else ""

    @app.get("/api/health")
    def health():
        try:
            loaded = bool(llm.is_loaded())
        except Exception:
            loaded = False
        return {
            "status": "ok",
            "version": __version__,
            "model_loaded": loaded,
            "captures_waiting": store.count_waiting(),
        }

    # --- Pairing and devices -------------------------------------------------------

    @app.post("/api/pair/start")
    def pair_start():
        return pairing.start_pairing()

    @app.get("/api/pair/status")
    def pair_status():
        return pairing.status()

    @app.post("/api/pair/cancel")
    def pair_cancel():
        pairing.cancel_pairing()
        return {"ok": True}

    @app.post("/api/pair/claim")
    def pair_claim(request: Request, body: dict = Body(default_factory=dict)):
        try:
            return pairing.claim(
                str(body.get("code") or ""),
                user_agent=request.headers.get("user-agent", ""),
                platform=str(body.get("platform") or ""),
                ip=request_ip(request),
                standalone=bool(body.get("standalone", False)),
                name=str(body.get("name") or ""),
            )
        except PairingError as e:
            return error(str(e), e.status)

    @app.post("/api/client/hello")
    def client_hello(request: Request, body: dict = Body(default_factory=dict)):
        token = request.headers.get(TOKEN_HEADER, "")
        if hmac.compare_digest(token.encode(), config.token.encode()):
            return {"ok": True, "device": None}
        device = pairing.hello(
            token,
            standalone=bool(body.get("standalone", False)),
            platform=str(body.get("platform") or ""),
            ip=request_ip(request),
        )
        if device is None:
            return error("missing or wrong token", 401)
        return {"ok": True, "device": device}

    @app.get("/api/devices")
    def devices_list():
        return {"devices": pairing.list_devices()}

    @app.delete("/api/devices/{device_id}")
    def devices_delete(device_id: str):
        if not pairing.revoke(device_id):
            return error(f"no device {device_id!r}", 404)
        return {"ok": True}

    @app.get("/api/spaces")
    def list_spaces():
        return {"spaces": [s.as_dict() for s in store.load_spaces()] + [UNSURE.as_dict()]}

    @app.get("/api/search")
    def api_search(q: str = "", limit: int = 50):
        return search.search_library(store, q, limit=limit)

    @app.get("/api/trust")
    def api_trust(limit: int = 100):
        return trust.summary(store, config.library_dir, limit=limit)

    @app.get("/api/cloud/settings")
    def api_cloud_settings():
        return cloud_settings.public_view(config, config.library_dir)

    @app.put("/api/cloud/settings")
    def api_cloud_settings_save(body: dict = Body(default_factory=dict)):
        try:
            saved = cloud_settings.save(config, config.library_dir, body)
            services.cloud_llm = cloud_settings.build_cloud_llm(config, config.library_dir)
            return saved
        except cloud_settings.CloudSettingsError as e:
            return error(str(e), 422)

    @app.post("/api/cloud/test")
    def api_cloud_test(body: dict = Body(default_factory=dict)):
        try:
            candidate = cloud_settings.build_candidate_llm(config, config.library_dir, body)
        except cloud_settings.CloudSettingsError as e:
            return error(str(e), 422)
        try:
            ok = bool(candidate.is_up())
        except Exception as e:
            return error(f"Could not reach the cloud endpoint: {e}", 502)
        if not ok:
            return error("Could not reach the cloud endpoint. Check the URL, API key and that the server is running.", 502)
        return {"ok": True, "api_url": getattr(candidate, "url", ""), "model": getattr(candidate, "model", "")}

    @app.get("/api/graph")
    def api_graph(space_id: str | None = None):
        try:
            local = graph.local_graph(store, space_id)
        except graph.GraphError as e:
            return error(str(e), e.status)
        available, reason = analysis.cloud_available(config, services.cloud_llm)
        feature = cloud_settings.feature_enabled(config.library_dir, "graph_analysis")
        scope = local["scope"]
        stored = graph.load_analyses(config.library_dir).get(scope)
        return {
            "local": local,
            "analysis": stored,
            "cloud": {
                "available": bool(available and feature),
                "configured": available,
                "feature_enabled": feature,
                "model": config.cloud_model if available else "",
                "reason": reason if not available else ("" if feature else "Cloud graph analysis is turned off in Trust → Cloud intelligence."),
            },
        }

    @app.post("/api/graph/cloud")
    def api_graph_cloud(body: dict = Body(default_factory=dict)):
        if not body.get("confirm"):
            return error("confirm must be true to send the knowledge graph to the cloud model", 422)
        if not cloud_settings.feature_enabled(config.library_dir, "graph_analysis"):
            return error("Cloud graph restructuring is turned off in Trust → Cloud intelligence.", 403)
        try:
            space_id = body.get("space_id")
            if space_id in ("", "all", None):
                space_id = None
            return graph.cloud_restructure(store, clock, config, services.cloud_llm, space_id)
        except graph.GraphError as e:
            return error(str(e), e.status)

    @app.get("/api/graph/report")
    def api_graph_report(space_id: str | None = None):
        scope = "all" if space_id in ("", "all", None) else space_id
        analysis = graph.load_analyses(config.library_dir).get(scope)
        if not analysis:
            return error("No cloud graph analysis is saved for this scope.", 404)
        return {
            "filename": f"onsaemiro-graph-analysis-{scope}.md",
            "markdown": graph.analysis_markdown(analysis),
        }

    @app.post("/api/graph/apply")
    def api_graph_apply(body: dict = Body(default_factory=dict)):
        if not body.get("confirm"):
            return error("confirm must be true to apply the cloud graph proposal to your Library", 422)
        scope = "all" if body.get("space_id") in ("", "all", None) else str(body.get("space_id"))
        analysis = graph.load_analyses(config.library_dir).get(scope)
        if not analysis:
            return error("No cloud graph analysis is saved for this scope.", 409)
        if analysis.get("applied"):
            return error("This cloud graph proposal has already been applied.", 409)
        try:
            return graph.apply_proposal(store, clock, config, scope, analysis)
        except graph.GraphError as e:
            return error(str(e), e.status)
        except Exception as e:
            return error(f"Could not apply the graph proposal: {e}", 422)

    @app.get("/api/library/format")
    def api_library_format():
        return {
            "marker": library_format.load_marker(config.library_dir),
            "validation": library_format.validate_library(config.library_dir),
        }

    @app.get("/api/settings")
    def api_settings():
        return preferences.languages(config, config.library_dir)

    @app.put("/api/settings/languages")
    def api_settings_languages(body: dict = Body(default_factory=dict)):
        try:
            return preferences.set_languages(store, clock, config, stt, config.library_dir, body.get("languages", []))
        except preferences.PreferenceError as e:
            return error(str(e), 422)

    @app.get("/api/calendar/now")
    def api_calendar_now():
        return calendar_context.context_for(store, config, clock.now())

    @app.get("/api/challenges")
    def api_challenges(target_type: str | None = None, target_id: str | None = None):
        return challenges.list_challenges(config.library_dir, target_type, target_id)

    @app.post("/api/challenges")
    def api_add_challenge(body: dict = Body(default_factory=dict)):
        try:
            return challenges.add_challenge(store, clock, config.library_dir, body)
        except challenges.ChallengeError as e:
            return error(str(e), 422)

    @app.post("/api/challenges/{challenge_id}/resolve")
    def api_resolve_challenge(challenge_id: str, body: dict = Body(default_factory=dict)):
        try:
            return challenges.resolve_challenge(store, clock, config.library_dir, challenge_id, str(body.get("resolution") or ""))
        except NotFound as e:
            return error(str(e), 404)

    @app.get("/api/export")
    def api_export():
        root = config.library_dir
        if not root.is_dir():
            return error("Library folder not found", 404)
        try:
            content = library_format.export_library_zip(root)
        except library_format.LibraryFormatError as e:
            return error(str(e), 422)
        return Response(content=content, media_type="application/zip",
                        headers={"Content-Disposition": 'attachment; filename="Onsaemiro-Library.zip"'})

    @app.post("/api/share")
    async def api_share(request: Request):
        ctype = request.headers.get("content-type", "")
        try:
            if "application/json" in ctype:
                data = await request.json()
            else:
                data = dict(await request.form())
        except Exception:
            return error("send JSON or form data", 422)
        parts = []
        for key in ("title", "text", "url"):
            value = str((data or {}).get(key) or "").strip()
            if value:
                parts.append(value)
        text = "\n\n".join(parts)
        if not text:
            return error("nothing to share", 422)
        now = clock.now()
        capture_id = f"s-{now.strftime('%Y%m%d-%H%M%S')}-{secrets.token_hex(3)}"
        try:
            return await run_in_threadpool(
                intake.hand_off, store, clock, capture_id=capture_id, kind="text",
                captured_at=now.isoformat(), text=text, audio=None, audio_filename=None,
            )
        except intake.IntakeError as e:
            return error(str(e), 422)

    @app.get("/api/assistants")
    def api_assistants():
        return assistants.list_assistants(config.library_dir)

    @app.post("/api/assistants")
    def api_add_assistant(body: dict = Body(default_factory=dict)):
        try:
            return assistants.create_assistant(store, clock, config.library_dir, body)
        except assistants.AssistantError as e:
            return error(str(e), 422)

    @app.delete("/api/assistants/{assistant_id}")
    def api_delete_assistant(assistant_id: str):
        try:
            return assistants.delete_assistant(store, clock, config.library_dir, assistant_id)
        except NotFound as e:
            return error(str(e), 404)

    @app.post("/api/assistants/{assistant_id}/run")
    async def api_run_assistant(assistant_id: str):
        try:
            return await run_in_threadpool(assistants.run_assistant, store, clock, config.library_dir, asker, assistant_id)
        except NotFound as e:
            return error(str(e), 404)
        except AskError as e:
            return error(str(e), e.status)

    @app.put("/api/spaces/{space_id}/policy")
    def put_space_policy(space_id: str, body: dict = Body(default_factory=dict)):
        try:
            return trust.set_cloud_allowed(store, clock, config.library_dir, space_id, bool(body.get("cloud_allowed", False)))
        except NotFound as e:
            return error(str(e), 404)

    @app.get("/api/templates")
    def api_templates():
        return {"templates": list_templates(config.library_dir)}

    @app.post("/api/templates")
    def post_template(body: dict = Body(default_factory=dict)):
        import json as _json
        name = str(body.get("name") or "").strip()
        addendum = str(body.get("addendum") or "").strip()
        if not name or not addendum:
            return error("name and addendum are required", 422)
        tid = str(body.get("id") or name).strip().lower()
        tid = "-".join("".join(c if c.isalnum() else " " for c in tid).split())
        if not tid:
            return error("template id is required", 422)
        path = config.library_dir / "templates.json"
        try:
            existing = _json.loads(path.read_text(encoding="utf-8")) if path.is_file() else []
        except (OSError, ValueError):
            existing = []
        existing = [t for t in existing if isinstance(t, dict) and t.get("id") != tid]
        existing.append({"id": tid, "name": name, "description": str(body.get("description") or "").strip(), "addendum": addendum})
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(_json.dumps(existing, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
        return {"templates": list_templates(config.library_dir)}

    @app.get("/api/sources")
    def api_sources():
        return sources.list_sources(store)

    @app.post("/api/sources")
    def post_source(body: dict = Body(default_factory=dict)):
        try:
            return sources.create_source(store, clock, body)
        except sources.SourceError as e:
            return error(str(e), 422)

    @app.get("/api/sources/{source_id}")
    def get_source(source_id: str):
        try:
            return sources.get_source(store, source_id)
        except NotFound as e:
            return error(str(e), 404)

    @app.delete("/api/sources/{source_id}")
    def delete_source(source_id: str):
        try:
            return sources.delete_source(store, clock, source_id)
        except NotFound as e:
            return error(str(e), 404)

    @app.post("/api/import/hex-meetings")
    def import_hex_meetings(limit: int = Body(20, embed=True)):
        try:
            return hex_meetings.import_hex_meetings(store, clock, limit=limit)
        except hex_meetings.HexMeetingError as e:
            return error(str(e), 422)

    @app.get("/api/spaces/{space_id}/brief")
    def space_brief(space_id: str):
        try:
            return briefs.build_brief(store, clock, space_id)
        except NotFound as e:
            return error(str(e), 404)

    @app.get("/api/consolidate")
    def consolidate_scan():
        return consolidate.scan(store)

    @app.post("/api/research")
    def post_research(body: dict = Body(default_factory=dict)):
        try:
            return research.run_research(
                store, clock, llm, str(body.get("question") or ""),
                max_sources=int(body.get("max_sources") or 4), lock=model_lock,
            )
        except (research.ResearchError, ValueError) as e:
            return error(str(e), 422)

    @app.post("/api/research/accept")
    def post_research_accept(body: dict = Body(default_factory=dict)):
        try:
            return research.accept_research(store, clock, body)
        except research.ResearchError as e:
            return error(str(e), 422)

    @app.post("/api/consolidate/merge")
    def consolidate_merge(body: dict = Body(default_factory=dict)):
        try:
            return consolidate.merge_memories(store, clock, str(body.get("space_id") or ""),
                                              str(body.get("keep_id") or ""), list(body.get("delete_ids") or []))
        except (NotFound, ValueError) as e:
            return error(str(e), 404 if isinstance(e, NotFound) else 422)

    @app.get("/api/connectivity")
    def connectivity():
        support = Path(os.environ.get(
            "ONSAEMIRO_APP_SUPPORT",
            str(Path.home() / "Library" / "Application Support" / "Onsaemiro"),
        ))
        connections: dict = {}
        try:
            connections = json.loads((support / "connections.json").read_text(encoding="utf-8"))
        except (OSError, ValueError):
            pass
        tunnel: dict = {}
        try:
            tunnel = json.loads((support / "tunnel-status.json").read_text(encoding="utf-8"))
        except (OSError, ValueError):
            pass
        lan_ip = next((a for a in config.listen if a not in ("127.0.0.1", "localhost") and ":" not in a), "127.0.0.1")
        ts_url = tunnel.get("url") if tunnel.get("state") == "running" else ""
        provisions = [
            {
                "id": "router-wireguard",
                "name": "Router WireGuard",
                "url": f"https://{lan_ip}:{config.port}/app/",
                "enabled": bool(connections.get("routerEnabled", True)),
            },
            {
                "id": "tailscale",
                "name": "Tailscale",
                "url": ts_url or "",
                "enabled": bool(connections.get("tailscaleEnabled", False)) and bool(ts_url),
            },
        ]
        default = connections.get("defaultRoute", "router-wireguard")
        enabled_ids = [p["id"] for p in provisions if p["enabled"]]
        if default not in enabled_ids:
            default = enabled_ids[0] if enabled_ids else ""
        return {"default": default, "provisions": provisions}

    # --- Library: curation, Space context and activity (Mac app pages) -----------------
    @app.get("/api/pack")
    def api_pack():
        return pack.build_pack(store, clock)

    @app.get("/api/library/overview")
    def library_overview():
        return library.overview(store)

    @app.post("/api/library/refresh-index")
    def library_refresh_index():
        store.refresh_indexes()
        return {"ok": True}

    @app.get("/api/spaces/{space_id}/memories")
    def space_memories(space_id: str):
        try:
            return library.space_detail(store, space_id)
        except NotFound as e:
            return error(str(e), 404)

    @app.post("/api/spaces/{space_id}/memories")
    def create_memory(space_id: str, body: dict = Body(default_factory=dict)):
        try:
            return library.create_memory(store, clock, space_id, body)
        except NotFound as e:
            return error(str(e), 404)
        except library.CurationError as e:
            return error(str(e), 422)

    @app.get("/api/todos")
    def list_all_todos():
        items = []
        for space in [*store.load_spaces(), UNSURE]:
            for index, todo in enumerate(store.list_todos(space.id)):
                items.append({
                    "space": space.id,
                    "space_name": space.name,
                    "index": index,
                    "text": todo.text,
                    "done": todo.done,
                })
        return {"todos": items}

    @app.post("/api/todos")
    def add_todo(body: dict = Body(default_factory=dict)):
        space_id = str(body.get("space") or "").strip()
        text = " ".join(str(body.get("text") or "").split())
        if not text:
            return error("text is required", 422)
        known = {space.id for space in [*store.load_spaces(), UNSURE]}
        if space_id not in known:
            return error(f"unknown Space {space_id!r}", 404)
        store.add_todo(space_id, text)
        store.append_event({
            "type": "todo_added", "time": clock.now().isoformat(), "space": space_id, "text": text,
        })
        return {"ok": True, "todo": {"space": space_id, "text": text, "done": False}}

    @app.patch("/api/todos")
    def update_todo(body: dict = Body(default_factory=dict)):
        space_id = str(body.get("space") or "").strip()
        known = {space.id for space in [*store.load_spaces(), UNSURE]}
        if space_id not in known:
            return error(f"unknown Space {space_id!r}", 404)
        try:
            index = int(body.get("index"))
        except (TypeError, ValueError):
            return error("index must be an integer", 422)
        done = bool(body.get("done", True))
        try:
            todo = store.set_todo_done(space_id, index, done)
        except NotFound as e:
            return error(str(e), 404)
        store.append_event({
            "type": "todo_updated", "time": clock.now().isoformat(),
            "space": space_id, "text": todo.text, "done": todo.done,
        })
        return {"ok": True, "todo": {"space": todo.space, "text": todo.text, "done": todo.done}}

    @app.patch("/api/memories/{memory_id}")
    def edit_memory(memory_id: str, body: dict = Body(default_factory=dict)):
        try:
            return library.edit_memory(store, clock, memory_id, body)
        except NotFound as e:
            return error(str(e), 404)
        except library.CurationError as e:
            return error(str(e), 422)

    @app.delete("/api/memories/{memory_id}")
    def delete_memory(memory_id: str):
        try:
            return library.delete_memory(store, clock, memory_id)
        except NotFound as e:
            return error(str(e), 404)

    @app.get("/api/spaces/{space_id}/context")
    def space_context(space_id: str):
        try:
            return library.space_context(store, config, space_id)
        except NotFound as e:
            return error(str(e), 404)

    @app.get("/api/activity")
    def get_activity(limit: int = 200):
        return library.activity(store, limit)

    # --- Hand-off -------------------------------------------------------------------
    @app.post("/api/shortcut/capture")
    async def shortcut_capture(request: Request):
        ctype = request.headers.get("content-type", "")
        try:
            if "application/json" in ctype:
                data = await request.json()
            else:
                data = dict(await request.form())
        except Exception:
            return error("send JSON with a text field", 422)
        text = str((data or {}).get("text") or "").strip()
        if not text:
            return error("text is required", 422)
        now = clock.now()
        capture_id = f"s-{now.strftime('%Y%m%d-%H%M%S')}-{secrets.token_hex(3)}"
        try:
            return await run_in_threadpool(
                intake.hand_off, store, clock, capture_id=capture_id, kind="text",
                captured_at=now.isoformat(), text=text, audio=None, audio_filename=None,
            )
        except intake.IntakeError as e:
            return error(str(e), 422)

    @app.post("/api/captures")
    async def post_capture(
        capture_id: str | None = Form(None),
        kind: str | None = Form(None),
        captured_at: str | None = Form(None),
        text: str | None = Form(None),
        template: str | None = Form(None),
        context: str | None = Form(None),
        audio: UploadFile | None = File(None),
        image: UploadFile | None = File(None),
        images: list[UploadFile] | None = File(None),
    ):
        audio_bytes = await audio.read() if audio is not None else None
        image_bytes = await image.read() if image is not None else None
        image_list = [
            (await item.read(), item.filename) for item in (images or [])
        ]
        try:
            return await run_in_threadpool(
                intake.hand_off,
                store,
                clock,
                capture_id=capture_id,
                kind=kind,
                captured_at=captured_at,
                text=text,
                audio=audio_bytes,
                audio_filename=audio.filename if audio is not None else None,
                image=image_bytes,
                image_filename=image.filename if image is not None else None,
                images=image_list,
                template=template,
                context=context,
            )
        except intake.IntakeError as e:
            return error(str(e), 422)

    @app.get("/api/captures/{capture_id}/raw")
    def capture_raw(capture_id: str, file: str | None = None):
        try:
            meta = store.get_capture(capture_id)
            filename = file or meta.raw_file
            raw = store.read_file(capture_id, filename)
        except (NotFound, StoreError) as e:
            return error(str(e), 404)
        media_type = RAW_MEDIA_TYPES.get(PurePath(filename).suffix.lower(), "application/octet-stream")
        return Response(raw, media_type=media_type, headers={"Cache-Control": "private, max-age=3600"})

    # --- Review -------------------------------------------------------------------
    @app.get("/api/review")
    def get_review():
        available, _reason = analysis.cloud_available(config, services.cloud_llm)
        feature = cloud_settings.feature_enabled(config.library_dir, "review_compare")
        return review.pending_review(store, cloud_available=bool(available and feature),
                                     cloud_model=config.cloud_model if available else "")

    @app.post("/api/captures/{capture_id}/cloud-compare")
    def cloud_compare(capture_id: str, body: dict = Body(default_factory=dict)):
        if not body.get("confirm"):
            return error("confirm must be true to send this Capture to the cloud model", 422)
        if not cloud_settings.feature_enabled(config.library_dir, "review_compare"):
            return error("Cloud Capture comparison is turned off in Trust → Cloud intelligence.", 403)
        try:
            meta = store.get_capture(capture_id)
            return analysis.compare_capture(store, clock, config, meta, services.cloud_llm)
        except NotFound as e:
            return error(str(e), 404)
        except analysis.AnalysisError as e:
            return error(str(e), e.status)

    @app.post("/api/review/actions")
    def review_action(body: dict = Body(default_factory=dict)):
        try:
            action = ReviewAction.model_validate(body)
        except ValidationError as e:
            return error(f"invalid review action: {e.errors()[0]['msg']}", 422)
        try:
            return review.apply_action(store, clock, action)
        except NotFound as e:
            return error(str(e), 404)
        except Conflict as e:
            return error(str(e), 409)
        except StoreError as e:
            return error(str(e), 422)

    @app.post("/api/captures/{capture_id}/wanted-sooner")
    def wanted_sooner(capture_id: str):
        try:
            review.wanted_sooner(store, clock, capture_id)
        except NotFound as e:
            return error(str(e), 404)
        return {"ok": True}

    @app.get("/review")
    def review_page():
        return page("review.html")

    @app.get("/spaces")
    def spaces_page():
        return page("spaces.html")

    @app.get("/todos")
    def todos_page():
        return page("todos.html")

    @app.get("/context")
    def context_page():
        return page("context.html")

    @app.get("/activity")
    def activity_page():
        return page("activity.html")

    # --- Ask -------------------------------------------------------------------------
    @app.post("/api/ask/preload")
    def preload(space_id: str = Body(""), conversation_id: str = Body("")):
        try:
            asker.preload(space_id, conversation_id)
        except AskError as e:
            return error(str(e), e.status)
        return {"ok": True}

    @app.post("/api/ask")
    async def post_ask(
        space_id: str = Form(""),
        conversation_id: str = Form(""),
        channel: str = Form(""),
        mode: str = Form(""),
        question: str | None = Form(None),
        use_cloud: str | None = Form(None),
        audio: UploadFile | None = File(None),
    ):
        audio_bytes = await audio.read() if audio is not None else None
        use_cloud_flag = str(use_cloud or "").lower() in ("1", "true", "yes", "on")
        if use_cloud_flag and not cloud_settings.feature_enabled(config.library_dir, "ask"):
            return error("Cloud Ask is turned off in Trust → Cloud intelligence.", 403)
        try:
            return await run_in_threadpool(
                asker.ask,
                space_id=space_id,
                conversation_id=conversation_id,
                channel=channel,
                mode=mode,
                question=question,
                audio=audio_bytes,
                audio_filename=audio.filename if audio is not None else None,
                use_cloud=use_cloud_flag,
            )
        except AskError as e:
            return error(str(e), e.status)

    @app.post("/api/ask/{ask_id}/helped")
    def helped(ask_id: str):
        try:
            asker.helped(ask_id)
        except AskError as e:
            return error(str(e), e.status)
        return {"ok": True}

    @app.get("/api/tts")
    def tts_voices():
        return {"voices": tts.voices(), "default": getattr(tts, "default_voice", "") or ""}

    @app.post("/api/speak")
    def speak(text: str = Body(""), language: str = Body("en"), voice: str = Body("")):
        try:
            return Response(asker.speak(text, language, voice=voice or None), media_type="audio/wav")
        except AskError as e:
            return error(str(e), e.status)

    # --- Report ----------------------------------------------------------------------
    @app.get("/api/report")
    def get_report(start: str | None = None):
        if start:
            try:
                start_date = dt.date.fromisoformat(start)
            except ValueError:
                return error(f"start {start!r} is not a date like 2026-12-14", 422)
        elif config.validation_start:
            start_date = config.validation_start
        else:
            return error("no start date: set validation_start in the config or pass ?start=YYYY-MM-DD", 422)
        return report.compute(store.read_events(), start_date, config.tz)

    @app.get("/report")
    def report_page():
        return page("report.html")

    @app.get("/ask")
    def ask_page():
        return page("ask.html")

    @app.get("/search")
    def search_page():
        return page("search.html")

    @app.get("/sources")
    def sources_page():
        return page("sources.html")

    @app.get("/research")
    def research_page():
        return page("research.html")

    @app.get("/consolidate")
    def consolidate_page():
        return page("consolidate.html")

    @app.get("/trust")
    def trust_page():
        return page("trust.html")

    @app.get("/graph")
    def graph_page():
        return page("graph.html")

    @app.get("/assistants")
    def assistants_page():
        return page("assistants.html")

    @app.get("/pair")
    def pair_page():
        return page("pair.html")

    @app.get("/pair/ca.mobileconfig")
    def pair_ca_profile():
        if not config.tls_enabled:
            return error("HTTPS is not configured on this Base", 404)
        cert_dir = Path(config.tls_cert).parent
        der_path = cert_dir / "onsaemiro-ca.cer"
        pem_path = cert_dir / "onsaemiro-ca.pem"
        if der_path.is_file():
            der = der_path.read_bytes()
        elif pem_path.is_file():
            from cryptography import x509
            from cryptography.hazmat.primitives import serialization
            der = x509.load_pem_x509_certificate(pem_path.read_bytes()).public_bytes(serialization.Encoding.DER)
        else:
            return error("home CA certificate not found", 404)
        return Response(ca_profile(der), media_type="application/x-apple-aspen-config",
                        headers={"Content-Disposition": 'inline; filename="Onsaemiro-CA.mobileconfig"'})

    @app.get("/pair/ca.pem")
    def pair_ca_pem():
        if not config.tls_enabled:
            return error("HTTPS is not configured on this Base", 404)
        pem_path = Path(config.tls_cert).parent / "onsaemiro-ca.pem"
        if not pem_path.is_file():
            return error("home CA certificate not found", 404)
        return Response(pem_path.read_bytes(), media_type="application/x-pem-file",
                        headers={"Cache-Control": "no-cache"})

    @app.get("/")
    def index():
        return page("index.html")

    @app.get("/app", include_in_schema=False)
    def phone_app_redirect():
        return RedirectResponse("/app/", status_code=308)

    @app.get("/app/")
    def phone_app():
        return page("app/app.html")

    @app.get("/app/{name}")
    def phone_app_file(name: str):
        media_type = PHONE_APP_FILES.get(name)
        if media_type is None:
            return error("not found", 404)
        headers = {}
        if name == "sw.js":
            headers = {"Cache-Control": "no-cache", "Service-Worker-Allowed": "/app/"}
        return Response((PHONE_APP / name).read_bytes(), media_type=media_type, headers=headers)

    @app.get("/common.js")
    def common_js():
        return Response((PAGES / "common.js").read_text(encoding="utf-8"), media_type="text/javascript")

    @app.get("/common.css")
    def common_css():
        return Response((PAGES / "common.css").read_text(encoding="utf-8"), media_type="text/css")

    return app


def error(message: str, status: int) -> JSONResponse:
    return JSONResponse({"error": message}, status_code=status)


def ca_profile(der_cert: bytes) -> bytes:
    """An iOS configuration profile that installs the home CA certificate."""
    cert_b64 = base64.b64encode(der_cert).decode("ascii")
    profile_uuid = str(uuid.uuid4())
    payload_uuid = str(uuid.uuid4())
    xml = f"""<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0"><dict>
<key>PayloadContent</key><array><dict>
<key>PayloadCertificateFileName</key><string>Onsaemiro home CA.cer</string>
<key>PayloadContent</key><data>{cert_b64}</data>
<key>PayloadDescription</key><string>Onsaemiro home certificate authority</string>
<key>PayloadDisplayName</key><string>Onsaemiro home CA</string>
<key>PayloadIdentifier</key><string>com.onsaemiro.ca.root</string>
<key>PayloadType</key><string>com.apple.security.root</string>
<key>PayloadUUID</key><string>{payload_uuid}</string>
<key>PayloadVersion</key><integer>1</integer>
</dict></array>
<key>PayloadDescription</key><string>Installs the Onsaemiro home CA on this device.</string>
<key>PayloadDisplayName</key><string>Onsaemiro home CA</string>
<key>PayloadIdentifier</key><string>com.onsaemiro.ca</string>
<key>PayloadType</key><string>Configuration</string>
<key>PayloadUUID</key><string>{profile_uuid}</string>
<key>PayloadVersion</key><integer>1</integer>
</dict></plist>
"""
    return xml.encode("utf-8")


def page(name: str) -> HTMLResponse:
    return HTMLResponse((PAGES / name).read_text(encoding="utf-8"))
