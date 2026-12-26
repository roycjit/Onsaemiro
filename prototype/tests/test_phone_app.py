# SPDX-License-Identifier: Apache-2.0
"""Ticket: phone app. The /app/ files: served without a token, with the right types."""

from __future__ import annotations

import json

import pytest

FILES = {
    "/app/": "text/html",
    "/app/app.js": "text/javascript",
    "/app/app.css": "text/css",
    "/app/sw.js": "text/javascript",
    "/app/manifest.webmanifest": "application/manifest+json",
    "/app/icon-180.png": "image/png",
    "/app/icon-512.png": "image/png",
}


@pytest.mark.parametrize("path,media_type", FILES.items())
def test_app_file_served_without_token(fh, path, media_type):
    r = fh.client.get(path, headers={"X-Companion-Token": ""})
    assert r.status_code == 200
    assert r.headers["content-type"].startswith(media_type)
    assert r.content


def test_app_without_slash_redirects(fh):
    r = fh.client.get("/app", follow_redirects=False)
    assert r.status_code in (301, 307, 308)
    assert r.headers["location"].endswith("/app/")


def test_manifest_makes_a_standalone_app(fh):
    m = json.loads(fh.client.get("/app/manifest.webmanifest").content)
    assert m["name"] == "Companion"
    assert m["start_url"] == "/app/"
    assert m["scope"] == "/app/"
    assert m["display"] == "standalone"
    assert {i["sizes"] for i in m["icons"]} == {"180x180", "512x512"}


def test_service_worker_is_never_cached_by_the_browser(fh):
    r = fh.client.get("/app/sw.js")
    assert r.headers["cache-control"] == "no-cache"
    assert r.headers["service-worker-allowed"] == "/app/"


def test_service_worker_caches_every_shell_file(fh):
    sw = fh.client.get("/app/sw.js").text
    for path in FILES:
        if path != "/app/sw.js":
            assert f'"{path}"' in sw


def test_service_worker_never_caches_the_api(fh):
    assert '"/api/"' in fh.client.get("/app/sw.js").text


@pytest.mark.parametrize("path", ["/app/x.js", "/app/..%2Fapp.py", "/app/%2e%2e/app.py", "/app/app.html"])
def test_unknown_app_file_is_404(fh, path):
    assert fh.client.get(path).status_code == 404


def test_app_page_names_its_parts(fh):
    html = fh.client.get("/app/").text
    assert 'rel="manifest"' in html
    assert "apple-mobile-web-app-capable" in html
    assert "viewport-fit=cover" in html
    for tab in ("Capture", "Review", "Ask", "Report"):
        assert tab in html


def test_app_page_has_camera_and_gallery_photo_capture(fh):
    html = fh.client.get("/app/").text
    for marker in ["take-photo", "pick-photo", 'capture="environment"', "camera-input", "gallery-input", "photo-preview"]:
        assert marker in html
    js = fh.client.get("/app/app.js").text
    assert 'item.kind === "photo"' in js
    assert 'form.append("image"' in js
    assert "loadReviewPhotos" in js


def test_spaces_example_parses():
    from pathlib import Path

    from companion.spaces import parse_spaces

    text = (Path(__file__).resolve().parents[1] / "spaces.example.md").read_text(encoding="utf-8")
    spaces = parse_spaces(text)
    assert [s.name for s in spaces] == ["Projects", "Client work", "Travel", "Admin", "Learning", "Tools"]
    assert {s.name: s.kind for s in spaces}["Projects"] == "Project"
    assert all(s.inside and s.outside for s in spaces)


def test_phone_app_strips_markdown_for_local_and_base_tts(h):
    js = h.anon.get("/app/app.js").text
    assert "plainForSpeech" in js
    assert '.replace(/[*_`#~]+/g, "")' in js
    assert "splitSentences(plain)" in js
    assert "localSpeak(plain" in js


def test_phone_settings_copy_mentions_the_british_kokoro_base_voice(h):
    html = h.anon.get("/app/").text
    js = h.anon.get("/app/app.js").text
    sw = h.anon.get("/app/sw.js").text
    assert "Kokoro" in html and "British" in html
    assert "Kokoro" in js
    assert "companion-app-21" in sw


def test_phone_settings_has_a_british_voice_picker_with_preview(h):
    html = h.anon.get("/app/").text
    js = h.anon.get("/app/app.js").text
    sw = h.anon.get("/app/sw.js").text
    for marker in ["voice-picker", "voice-options", "voice-msg"]:
        assert marker in html
    assert "companionTtsVoice" in js
    assert "/api/tts" in js
    assert "previewVoice" in js
    assert "body.voice = voice" in js
    assert "companion-app-21" in sw


def test_phone_tabs_stay_light_and_report_lives_in_settings(fh):
    html = fh.anon.get("/app/").text
    tabs = html.split('<nav class="tabs"')[1].split("</nav>")[0]
    assert tabs.count("data-tab=") == 4
    assert 'data-tab="report"' not in tabs
    assert 'id="open-report"' in html
    assert 'id="setting-connection"' in html and "<details" in html


def test_phone_pairs_from_qr_fragment_and_reports_installed(fh):
    js = fh.anon.get("/app/app.js").text
    assert "/api/pair/claim" in js
    assert 'hash.get("pair")' in js
    assert "/api/client/hello" in js
    assert "isStandalone" in js
    html = fh.anon.get("/app/").text
    assert 'id="pair-code-input"' in html and 'id="pair-code-save"' in html


def test_capture_ui_supports_multiple_photos_and_combined_capture(fh):
    html = fh.anon.get("/app/").text
    for marker in ["photo-thumbs", "add-photo-tile", "audio-preview", "audio-player", "capture-state", "ready-status"]:
        assert marker in html
    # multi-select gallery input
    assert 'id="gallery-input" accept="image/*" multiple' in html or ('id="gallery-input"' in html and 'multiple' in html.split('id="gallery-input"')[1][:120])
    js = fh.anon.get("/app/app.js").text
    for marker in ['kind: "mixed"', 'append("images"', 'addPhotoFiles', 'submitCapture', 'showCaptureState', 'offline-save']:
        assert marker in js


def test_review_ui_has_cloud_comparison(fh):
    html = fh.anon.get("/review").text
    for marker in ["cloud-dialog", "cloud-confirm", "cloud_analysis", "Compare with cloud", "diff-changed-row"]:
        assert marker in html
    assert "cloud_capture_analysis" in fh.anon.get("/trust").text


def test_shared_desktop_header_groups_overflow_navigation(fh):
    js = fh.anon.get("/common.js").text
    css = fh.anon.get("/common.css").text
    assert "compactHeaderNav" in js
    assert "nav-more-panel" in css
    for path in ["/spaces", "/sources", "/consolidate", "/research", "/assistants", "/trust", "/context", "/activity", "/report"]:
        assert path in js
    assert "More" in js
