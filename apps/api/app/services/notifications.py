"""Notification channels + a best-effort dispatch helper.

A ``NotificationChannel`` delivers a short text to a member's registered
address. Two adapters ship:

* ``TelegramAdapter`` — Bot API ``sendMessage`` (``disable_notification=silent``).
* ``ConsoleAdapter`` — logs the message; the default when no Telegram token is
  configured, and what the tests assert against.

The agent-dispatch service calls :func:`dispatch_to_member` on ``question`` /
``blocker`` / ``done`` events. Delivery is **best-effort**: every adapter's
``send`` swallows its own errors and returns ``bool``; the dispatch helper
additionally guards against a missing channel/token so a notification failure
can never break the API request that triggered it."""

from __future__ import annotations

import logging
from typing import Protocol

import httpx
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import settings
from app.models import Member, MemberChannel

logger = logging.getLogger("queflow.notifications")

_TELEGRAM_TIMEOUT = 5.0  # seconds; a slow bot must not stall the request


class NotificationChannel(Protocol):
    """Delivers ``text`` to ``member`` at ``address`` for ``event``. The
    ``address`` (e.g. a Telegram chat_id) is passed per-call by the dispatcher —
    never stored on the adapter — so one adapter instance can serve concurrent
    dispatches without cross-delivery. Must never raise."""

    async def send(
        self, *, member: Member, event: str, text: str, silent: bool, address: str
    ) -> bool: ...


class ConsoleAdapter:
    """Logs the notification instead of sending it. Used when Telegram is
    unconfigured and in tests (where it's asserted against)."""

    def __init__(self) -> None:
        # Captured for test assertions: each entry is the kwargs of a send().
        self.sent: list[dict] = []

    async def send(
        self, *, member: Member, event: str, text: str, silent: bool, address: str
    ) -> bool:
        self.sent.append(
            {
                "member_id": member.id,
                "event": event,
                "text": text,
                "silent": silent,
                "address": address,
            }
        )
        logger.info(
            "notification[console] member=%s event=%s silent=%s: %s",
            member.id,
            event,
            silent,
            text,
        )
        return True


class TelegramAdapter:
    """Sends via the Telegram Bot API. ``disable_notification`` mirrors
    ``silent`` so alerts (question/blocker) buzz and routine updates (done) stay
    quiet. Never raises — network/HTTP errors are logged and reported as
    ``False``."""

    def __init__(self, token: str) -> None:
        self._token = token

    async def send(
        self, *, member: Member, event: str, text: str, silent: bool, address: str
    ) -> bool:
        url = f"https://api.telegram.org/bot{self._token}/sendMessage"
        # ``address`` is the member's telegram chat_id, passed per-call so a
        # shared adapter can't cross-deliver between concurrent dispatches.
        payload = {
            "chat_id": address,
            "text": text,
            "disable_notification": silent,
        }
        try:
            async with httpx.AsyncClient(timeout=_TELEGRAM_TIMEOUT) as http:
                resp = await http.post(url, json=payload)
            if resp.status_code != httpx.codes.OK:
                logger.warning(
                    "telegram send failed: status=%s body=%s", resp.status_code, resp.text[:200]
                )
                return False
            return True
        except httpx.HTTPError as exc:
            logger.warning("telegram send error for member=%s: %s", member.id, exc)
            return False


def get_default_channel() -> NotificationChannel:
    """The configured channel: Telegram when a token is set, else Console."""
    if settings.telegram_bot_token:
        return TelegramAdapter(settings.telegram_bot_token)
    return ConsoleAdapter()


async def _resolve_telegram_channel(
    session: AsyncSession, member: Member
) -> MemberChannel | None:
    return (
        await session.execute(
            select(MemberChannel).where(
                MemberChannel.member_id == member.id,
                MemberChannel.channel == "telegram",
            )
        )
    ).scalar_one_or_none()


async def dispatch_to_member(
    session: AsyncSession,
    *,
    member: Member | None,
    event: str,
    text: str,
    silent: bool,
    channel: NotificationChannel | None = None,
) -> bool:
    """Resolve ``member``'s telegram channel and deliver ``text`` over it.

    Best-effort: returns ``False`` (and logs) when there's no member, no
    registered channel, or delivery fails — never raises, so a callsite in a
    request handler stays safe.
    """
    if member is None:
        return False

    member_channel = await _resolve_telegram_channel(session, member)
    if member_channel is None:
        logger.info(
            "no telegram channel for member=%s; skipping %s notification", member.id, event
        )
        return False

    adapter = channel or get_default_channel()
    try:
        # The resolved address is passed per-call (not stored on the adapter),
        # so a shared adapter can't cross-deliver between concurrent dispatches.
        return await adapter.send(
            member=member,
            event=event,
            text=text,
            silent=silent,
            address=member_channel.address,
        )
    except Exception:  # noqa: BLE001 — defensive: a channel must never break the request
        logger.exception("notification dispatch raised for member=%s event=%s", member.id, event)
        return False
