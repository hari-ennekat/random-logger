"""The room wires agents, the bus, and spectators together and runs the show."""

from __future__ import annotations

import asyncio
import random
from dataclasses import dataclass

from .agent import Agent
from .brain import Brain
from .bus import MessageBus, Tap
from .crypto import CipherFactory, PlaintextCipher


@dataclass
class Character:
    name: str
    persona: str


class Room:
    def __init__(
        self,
        characters: list[Character],
        brain: Brain,
        topic: str,
        max_messages: int = 30,
        cipher_factory: CipherFactory = PlaintextCipher,
        max_concurrent_thinkers: int = 2,
        idle_range: tuple[float, float] = (8.0, 15.0),
        reaction_range: tuple[float, float] = (0.5, 2.0),
        seed: int | None = None,
    ) -> None:
        if len(characters) < 2:
            raise ValueError("need at least two characters to have a conversation")
        self.bus = MessageBus()
        self.topic = topic
        self.max_messages = max_messages
        self.cipher_factory = cipher_factory
        self.idle_range = idle_range
        self.reaction_range = reaction_range
        self.rng = random.Random(seed)
        self.floor = asyncio.Semaphore(max_concurrent_thinkers)
        self.done = asyncio.Event()
        self._sent = 0

        self.agents: list[Agent] = []
        for c in characters:
            agent = Agent(c.name, c.persona, brain, cipher_factory(c.name), rng=random.Random(self.rng.random()))
            agent.inbox = self.bus.join(c.name)
            self.agents.append(agent)

    def watch(self, tap: Tap) -> None:
        self.bus.add_tap(tap)

    def reserve_message(self) -> bool:
        """Claim one slot of the message budget. False once the budget is spent."""
        if self._sent >= self.max_messages:
            self.done.set()
            return False
        self._sent += 1
        if self._sent >= self.max_messages:
            self.done.set()
        return True

    async def run(self, timeout: float | None = None) -> None:
        starter = self.rng.choice(self.agents)
        tasks = [asyncio.create_task(a.run(self, starts=a is starter)) for a in self.agents]
        try:
            await asyncio.wait_for(self.done.wait(), timeout=timeout)
        except asyncio.TimeoutError:
            pass
        finally:
            self.done.set()
            # Let in-flight sends finish delivering, then stop everyone.
            await asyncio.sleep(0)
            for t in tasks:
                t.cancel()
            results = await asyncio.gather(*tasks, return_exceptions=True)
            for r in results:
                if isinstance(r, Exception) and not isinstance(r, asyncio.CancelledError):
                    raise r
