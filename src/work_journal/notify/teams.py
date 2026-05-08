"""Rung 1: Teams Notes-to-Self via Graph POST /chats/{id}/messages."""
from __future__ import annotations

from typing import Any, Callable

import httpx

from work_journal.notify._sanitize import sanitize_for_notification

GRAPH_BASE = "https://graph.microsoft.com/v1.0"
SEND_TIMEOUT_SEC = 10.0
MAX_TEAMS_MESSAGE_CHARS = 500


class RungUnavailable(Exception):
    """Raised by a rung to signal it cannot run *and* should be skipped fast (W2).

    Distinct from a runtime failure inside the rung. The ladder catches this
    like any other Exception and cascades to the next rung — but the rung itself
    avoids a 10s auth timeout when it knows the precondition (e.g., cached chatId)
    is missing on an AuthExpired-class failure.
    """


class ChatScopeMissing(RungUnavailable):
    """The token returned by `az` (or whatever auth source) lacks Chat.ReadWrite.

    Surfaces as 403 from POST /chats. Indicates the auth source is admin-only
    (Azure CLI's pre-consented scopes don't include personal chat scopes); the
    Teams notify rung is permanently unavailable until a different auth source
    is bootstrapped. Bootstrap treats this as a non-fatal warning; the failure
    ladder simply cascades to OneDrive FAILURE-*.md (rung 2).
    """


def resolve_notes_to_self_chat_id(
    *,
    acquire_token: Callable[[], str],
    http_get: Callable[..., httpx.Response] | None = None,
    http_post: Callable[..., httpx.Response] | None = None,
) -> str:
    """Resolve the Notes-to-Self (1:1 self-chat) chatId via Graph.

    Strategy (per RESEARCH Subsystem 4 recommendation): POST /chats with chatType=oneOnOne
    and members=[me] returns the existing self-chat (idempotent).

    Raises ChatScopeMissing on 403 — caller decides whether to treat as fatal
    (Phase 2 Teams source) or warning (Phase 1 bootstrap chatId pre-resolve).

    Caller is responsible for caching the result in state.notes_to_self_chat_id.
    """
    token = acquire_token()
    post = http_post if http_post is not None else httpx.post
    body = {
        "chatType": "oneOnOne",
        "members": [
            {
                "@odata.type": "#microsoft.graph.aadUserConversationMember",
                "roles": ["owner"],
                "user@odata.bind": f"{GRAPH_BASE}/me",
            }
        ],
    }
    r = post(
        f"{GRAPH_BASE}/chats",
        headers={"Authorization": f"Bearer {token}", "Content-Type": "application/json"},
        json=body,
        timeout=SEND_TIMEOUT_SEC,
    )
    if r.status_code == 403:
        raise ChatScopeMissing(
            "POST /chats returned 403 — current token lacks Chat.ReadWrite. "
            "az-borrowed Graph tokens don't include personal-chat scopes; "
            "Teams notify rung will skip and OneDrive FAILURE-*.md will be primary."
        )
    r.raise_for_status()
    data = r.json()
    chat_id = data.get("id")
    if not chat_id:
        raise RuntimeError(f"Notes-to-Self resolution returned no chat id: {data}")
    return chat_id


def notify_teams(
    error: BaseException,
    run_id: str,
    state: Any,  # work_journal.state.RunState — typed Any to avoid circular import
    *,
    acquire_token: Callable[[], str] | None = None,
    http_post: Callable[..., httpx.Response] | None = None,
    save_state: Callable[[Any], None] | None = None,
    resolve_chat_id: Callable[..., str] | None = None,
) -> None:
    """POST a failure summary to the user's Teams Notes-to-Self chat.

    If state.notes_to_self_chat_id is None, resolves it via resolve_chat_id and
    caches in state, then save_state(state) to persist the cache.

    `acquire_token` defaults to `auth.get_token(GRAPH_RESOURCE)` — the failure-notify
    ladder calls this rung positionally without supplying the callable, so the
    default binds the live token-source automatically.
    """
    post = http_post if http_post is not None else httpx.post
    if acquire_token is None:
        from work_journal import auth
        acquire_token = lambda: auth.get_token(auth.GRAPH_RESOURCE)

    if state.notes_to_self_chat_id is None:
        # W2 fast-path: AuthExpired with no cached chatId — skip immediately.
        if type(error).__name__ == "AuthExpired":
            raise RungUnavailable(
                "AuthExpired with no cached chatId — skipping rung 1 "
                "(would need a token to resolve self-chat)"
            )
        resolver = (
            resolve_chat_id if resolve_chat_id is not None else resolve_notes_to_self_chat_id
        )
        chat_id = resolver(acquire_token=acquire_token, http_post=post)
        state.notes_to_self_chat_id = chat_id
        if save_state is not None:
            save_state(state)
    else:
        chat_id = state.notes_to_self_chat_id

    token = acquire_token()
    sanitized = sanitize_for_notification(str(error))
    if len(sanitized) > MAX_TEAMS_MESSAGE_CHARS:
        sanitized = sanitized[: MAX_TEAMS_MESSAGE_CHARS - 3] + "..."
    message = (
        f"work-journal failure (run {run_id}): {sanitized}\n"
        f"Action: run `work-journal doctor` then re-bootstrap if needed."
    )
    body = {"body": {"contentType": "text", "content": message}}
    r = post(
        f"{GRAPH_BASE}/chats/{chat_id}/messages",
        headers={"Authorization": f"Bearer {token}", "Content-Type": "application/json"},
        json=body,
        timeout=SEND_TIMEOUT_SEC,
    )
    r.raise_for_status()
