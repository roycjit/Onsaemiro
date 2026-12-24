"""Review: the daily check of what Processing filed."""

from __future__ import annotations

from .models import CaptureMeta, Proposal, ReviewAction, short_summary
from .store import LibraryStore


def capture_view(store: LibraryStore, meta: CaptureMeta, proposals: list[Proposal]) -> dict:
    transcript = meta.transcript
    if transcript is None and meta.kind == "text":
        transcript = store.read_raw(meta.id).decode("utf-8", errors="replace")
    summary = meta.summary
    if not summary:
        if meta.kind == "photo":
            summary = meta.note or transcript
        else:
            summary = short_summary(transcript)
    view = {
        "capture_id": meta.id,
        "summary": summary,
        "kind": meta.kind,
        "status": meta.status,
        "transcript": transcript,
        "language": meta.language,
        "template": meta.template,
        "context": meta.context,
        "captured_at": meta.captured_at.isoformat(),
        "processed_at": meta.processed_at.isoformat() if meta.processed_at else None,
        "failure_reason": meta.failure_reason if meta.status == "failed" else None,
        "attempts": meta.attempts,
        "proposals": [proposal_view(p) for p in proposals],
    }
    if meta.kind == "photo":
        view["photo"] = f"/api/captures/{meta.id}/raw"
        if meta.note:
            view["note"] = meta.note
    return view


def proposal_view(p: Proposal) -> dict:
    return {
        "id": p.id,
        "kind": p.kind,
        "type": p.type,
        "text": p.text,
        "space": p.space,
        "people": p.people,
        "things": p.things,
        "importance": p.importance,
        "language": p.language,
        "fixes": p.fixes,
    }


def pending_review(store: LibraryStore) -> dict:
    return {"captures": [capture_view(store, meta, props) for meta, props in store.list_pending()]}


def apply_action(store: LibraryStore, clock, action: ReviewAction) -> dict:
    """Apply one review action and log it: approving logs "item approved" (with
    whether the item was fixed before), move, edit and delete log "item fixed"."""
    result = store.apply_review(action)
    now = clock.now().isoformat()
    for p, outcome in result.outcomes:
        if outcome == "approved":
            store.append_event(
                {"type": "item_approved", "time": now, "capture_id": p.capture_id, "proposal_id": p.id,
                 "kind": p.kind, "space": p.space, "fixed": bool(p.fixes)}
            )
        else:
            store.append_event(
                {"type": "item_fixed", "time": now, "capture_id": p.capture_id, "proposal_id": p.id,
                 "fix": outcome, "space": p.space}
            )
    return {"capture_id": result.capture_id, "proposals": [proposal_view(p) for p in result.proposals]}


def wanted_sooner(store: LibraryStore, clock, capture_id: str) -> None:
    store.get_capture(capture_id)  # raises NotFound
    store.append_event({"type": "wanted_sooner", "time": clock.now().isoformat(), "capture_id": capture_id})
