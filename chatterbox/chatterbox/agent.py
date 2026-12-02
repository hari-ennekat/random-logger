"""An agent: a persona with an inbox, a brain, and its own cipher."""

from __future__ import annotations

import asyncio
import random
from typing import TYPE_CHECKING

from .brain import Brain, Line
from .bus import UnknownRecipient
from .crypto import Cipher, DecryptionError
from .envelope import BROADCAST, Envelope

if TYPE_CHECKING:
    from .room import Room


class Agent:
    def __init__(self, name: str, persona: str, brain: Brain, cipher: Cipher, rng: random.Random | None = None) -> None:
        self.name = name
        self.persona = persona
        self.brain = brain
        self.cipher = cipher
        self.rng = rng or random.Random()
        self.history: list[Line] = []
        self.inbox: asyncio.Queue[Envelope] | None = None

    # -- receiving -------------------------------------------------------
    def _receive(self, env: Envelope) -> None:
        try:
            text = self.cipher.open(env.sender, env.recipient, env.payload, env.aad()).decode()
        except (DecryptionError, UnicodeDecodeError):
            return  # can't read it: as far as this agent knows, it never happened
        to = "everyone" if env.is_broadcast else env.recipient
        self.history.append(Line(env.sender, to, text))

    def _drain(self) -> int:
        assert self.inbox is not None
        n = 0
        while not self.inbox.empty():
            self._receive(self.inbox.get_nowait())
            n += 1
        return n

    # -- sending ---------------------------------------------------------
    async def say(self, room: Room, to: str, text: str) -> bool:
        recipient = BROADCAST if to in ("everyone", BROADCAST, "") else to
        if recipient != BROADCAST and recipient not in room.bus.members:
            recipient = BROADCAST  # model named someone who isn't here; just say it out loud
        if recipient == self.name:
            recipient = BROADCAST
        if not room.reserve_message():
            return False
        probe = Envelope(self.name, recipient, b"", self.cipher.name)
        payload = self.cipher.seal(self.name, recipient, text.encode(), probe.aad())
        env = Envelope(self.name, recipient, payload, self.cipher.name, id=probe.id, ts=probe.ts)
        try:
            await room.bus.publish(env)
        except UnknownRecipient:
            return False
        self.history.append(Line(self.name, "everyone" if recipient == BROADCAST else recipient, text))
        return True

    # -- main loop -------------------------------------------------------
    async def run(self, room: Room, starts: bool) -> None:
        assert self.inbox is not None
        others = [m for m in room.bus.members if m != self.name]
        first = starts
        while not room.done.is_set():
            if not first:
                try:
                    env = await asyncio.wait_for(self.inbox.get(), timeout=self.rng.uniform(*room.idle_range))
                    self._receive(env)
                except asyncio.TimeoutError:
                    if not self.history:
                        continue  # nobody has spoken yet; wait for the starter
                # A beat of "reading time" lets a few messages pile up, like real chat.
                await asyncio.sleep(self.rng.uniform(*room.reaction_range))
            first = False

            async with room.floor:  # limits how many agents think at once
                if room.done.is_set():
                    break
                self._drain()  # read anything that arrived while waiting for the floor
                decision = await self.brain.decide(self.name, self.persona, others, room.topic, self.history)
                if decision.action == "speak" and decision.message.strip():
                    await self.say(room, decision.to, decision.message.strip())
