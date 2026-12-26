"""Publish handshake-era list changes to authenticated standalone SSE streams."""

from __future__ import annotations

import asyncio
import time
from collections.abc import Callable
from dataclasses import dataclass

from anyio import CancelScope
from mcp.server.auth.provider import principal_components
from mcp.server.lowlevel import NotificationOptions, Server
from mcp.server.session import ServerSession
from starlette.datastructures import Headers
from toolframe_sdk import PluginError

# Match the SDK session limit and keep room in the worker RPC budget for calls.
MAX_SESSIONS = 10_000
MAX_RESOLVES = 16


class CatalogServer(Server):
    def get_capabilities(self, notification_options=None, *args, **kwargs):
        # The SDK derives modern capabilities separately from subscriptions/listen.
        options = NotificationOptions(
            tools_changed=True, resources_changed=True, prompts_changed=True
        )
        return super().get_capabilities(options, *args, **kwargs)


@dataclass
class Stream:
    reference: str
    principal: tuple[str, str | None, str | None]
    scopes: frozenset[str]
    visible: tuple[str, str, str]
    disconnect: Callable[[], None]
    task: asyncio.Task | None = None
    pending: bool = False


@dataclass
class Session:
    channel: ServerSession | None = None
    stream: Stream | None = None
    idle: asyncio.TimerHandle | None = None
    posts: int = 0


class ListChanges:
    """Keep one coalescing sender per active GET and no offline event history."""

    def __init__(self, provider, timeout):
        self.provider = provider
        self.timeout = timeout
        self.sessions: dict[str, Session] = {}
        self.limit = asyncio.Semaphore(MAX_RESOLVES)
        self.epoch = None

    def _session(self, sid):
        if sid not in self.sessions and len(self.sessions) >= MAX_SESSIONS:
            return None
        return self.sessions.setdefault(sid, Session())

    def _touch(self, sid, session):
        if session.idle:
            session.idle.cancel()
            session.idle = None
        if not session.stream and not session.posts:
            session.idle = asyncio.get_running_loop().call_later(
                self.timeout, self._forget, sid
            )

    def _forget(self, sid):
        session = self.sessions.pop(sid, None)
        if not session:
            return
        if session.idle:
            session.idle.cancel()
        if stream := session.stream:
            session.stream = None
            if stream.task:
                stream.task.cancel()
            stream.disconnect()

    async def close(self):
        pending = [
            session.stream.task
            for session in self.sessions.values()
            if session.stream and session.stream.task
        ]
        for sid in list(self.sessions):
            self._forget(sid)
        await asyncio.gather(*pending, return_exceptions=True)

    async def initialized(self, ctx, params):
        if ctx.request is None or ctx.session.client_params is None:
            return
        sid = ctx.request.headers.get("mcp-session-id")
        if sid and (session := self._session(sid)):
            session.channel = ctx.session
            self._touch(sid, session)

    def wrap(self, app):
        """Observe only HTTP requests accepted by the SDK's auth and session checks."""

        async def tracked(scope, receive, send):
            if scope["type"] != "http" or scope["path"] != "/mcp":
                return await app(scope, receive, send)
            sid = Headers(scope=scope).get("mcp-session-id")
            if not sid:
                return await app(scope, receive, send)
            method = scope["method"]
            stream = post = expiry = None

            async def observe(message):
                nonlocal stream, post, expiry
                if (
                    message["type"] == "http.response.start"
                    and 200 <= message["status"] < 300
                ):
                    if method == "DELETE":
                        self._forget(sid)
                    elif method == "GET":
                        token = scope["user"].access_token
                        catalog = self.provider.active
                        if token.claims["epoch"] == catalog.epoch and (
                            session := self._session(sid)
                        ):
                            stream = Stream(
                                token.token,
                                principal_components(token),
                                frozenset(token.scopes),
                                catalog.visible(token.claims["resources"]),
                                lifetime.cancel,
                            )
                            session.stream = stream
                            self._touch(sid, session)
                            if (expires := token.claims.get("expires_at")) is not None:
                                expiry = asyncio.get_running_loop().call_later(
                                    max(0, expires - time.time()), lifetime.cancel
                                )
                    elif post := self.sessions.get(sid):
                        post.posts += 1
                        self._touch(sid, post)
                await send(message)

            try:
                with CancelScope() as lifetime:
                    await app(scope, receive, observe)
                if lifetime.cancelled_caught:
                    await send({"type": "http.response.body", "body": b""})
            finally:
                if expiry:
                    expiry.cancel()
                session = self.sessions.get(sid)
                if post and session is post:
                    post.posts -= 1
                    self._touch(sid, post)
                if stream and session and session.stream is stream:
                    session.stream = None
                    if stream.task:
                        stream.task.cancel()
                    self._touch(sid, session)

        return tracked

    def published(self, epoch):
        if epoch != self.provider.active.epoch:
            return
        self.epoch = epoch
        for session in self.sessions.values():
            stream = session.stream
            if not stream or not session.channel:
                continue
            stream.pending = True
            if not stream.task or stream.task.done():
                stream.task = asyncio.create_task(self._send(session, stream))

    async def _send(self, session, stream):
        while stream.pending and session.stream is stream:
            async with self.limit:
                stream.pending = False
                try:
                    async with asyncio.timeout(5):
                        await self._refresh(session, stream)
                except PluginError as error:
                    # A newer publication can supersede this RPC while it waits.
                    if error.code == "stale_catalog":
                        continue
                    stream.disconnect()
                    return
                except Exception:  # noqa: BLE001 - fail closed on transport failures
                    stream.disconnect()
                    return

    async def _refresh(self, session, stream):
        catalog = self.provider.active
        if catalog.epoch != self.epoch:
            return
        token = await self.provider.resolve_token(stream.reference, catalog.epoch)
        if catalog is not self.provider.active or session.stream is not stream:
            return
        if (
            principal_components(token) != stream.principal
            or frozenset(token.scopes) != stream.scopes
        ):
            stream.disconnect()
            return
        visible = catalog.visible(token.claims["resources"])
        senders = (
            session.channel.send_tool_list_changed,
            session.channel.send_resource_list_changed,
            session.channel.send_prompt_list_changed,
        )
        for index, notify in enumerate(senders):
            if catalog is not self.provider.active or session.stream is not stream:
                return
            if visible[index] != stream.visible[index]:
                await notify()
                stream.visible = visible[: index + 1] + stream.visible[index + 1 :]
