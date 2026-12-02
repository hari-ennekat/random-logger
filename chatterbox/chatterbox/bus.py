"""In-memory async message bus.

Agents get an inbox queue each. Spectators register as *taps*: they see every
envelope exactly as it travels on the wire (i.e. possibly encrypted), including
private DMs the other agents can't see.

To run agents in separate processes or machines later, replace this class with
one backed by websockets/Redis/NATS keeping the same ``publish``/``inbox`` API.
"""

from __future__ import annotations

import asyncio
from typing import Awaitable, Callable

from .envelope import BROADCAST, Envelope

Tap = Callable[[Envelope], Awaitable[None] | None]


class UnknownRecipient(Exception):
    pass


class MessageBus:
    def __init__(self) -> None:
        self._inboxes: dict[str, asyncio.Queue[Envelope]] = {}
        self._taps: list[Tap] = []
        self.delivered = 0

    def join(self, name: str) -> asyncio.Queue[Envelope]:
        if name in self._inboxes or name == BROADCAST:
            raise ValueError(f"name {name!r} is taken")
        q: asyncio.Queue[Envelope] = asyncio.Queue()
        self._inboxes[name] = q
        return q

    def add_tap(self, tap: Tap) -> None:
        self._taps.append(tap)

    @property
    def members(self) -> list[str]:
        return list(self._inboxes)

    async def publish(self, env: Envelope) -> None:
        if env.is_broadcast:
            targets = [n for n in self._inboxes if n != env.sender]
        elif env.recipient in self._inboxes:
            targets = [env.recipient]
        else:
            raise UnknownRecipient(env.recipient)

        for tap in self._taps:
            result = tap(env)
            if asyncio.iscoroutine(result):
                await result

        for name in targets:
            self._inboxes[name].put_nowait(env)
        self.delivered += 1
