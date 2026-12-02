import asyncio
import io
import json
from types import SimpleNamespace

from chatterbox.brain import ClaudeBrain, Decision, Line, MockBrain
from chatterbox.bus import MessageBus
from chatterbox.crypto import DecryptionError
from chatterbox.envelope import BROADCAST, Envelope
from chatterbox.room import Character, Room
from chatterbox.spectator import Spectator

CAST = [Character("A", "a"), Character("B", "b"), Character("C", "c")]


def fast_room(brain, **kw):
    return Room(CAST, brain, "testing", idle_range=(0.05, 0.1), reaction_range=(0, 0.01), seed=1, **kw)


class ToyCipher:
    """NOT real crypto: XOR with a per-owner key. Only here to exercise the seam.

    Owners listed in `can_read` share the key; everyone else gets DecryptionError.
    """

    name = "toy-xor"
    KEY = 0x5A
    MAGIC = b"TOY:"

    def __init__(self, owner, can_read):
        self.owner = owner
        self.has_key = owner in can_read

    def seal(self, sender, recipient, plaintext, aad):
        return self.MAGIC + bytes(b ^ self.KEY for b in plaintext)

    def open(self, sender, recipient, ciphertext, aad):
        if not self.has_key or not ciphertext.startswith(self.MAGIC):
            raise DecryptionError
        return bytes(b ^ self.KEY for b in ciphertext[len(self.MAGIC):])


def test_bus_routes_broadcasts_and_dms():
    async def go():
        bus = MessageBus()
        a, b, c = bus.join("A"), bus.join("B"), bus.join("C")
        seen = []
        bus.add_tap(seen.append)
        await bus.publish(Envelope("A", BROADCAST, b"hi all", "plaintext"))
        await bus.publish(Envelope("A", "B", b"psst", "plaintext"))
        assert a.qsize() == 0  # sender doesn't get its own broadcast
        assert b.qsize() == 2
        assert c.qsize() == 1  # C never sees the DM
        assert len(seen) == 2  # spectator sees everything

    asyncio.run(go())


def test_room_runs_and_respects_budget():
    async def go():
        room = fast_room(MockBrain(seed=3), max_messages=8)
        out = io.StringIO()
        room.watch(Spectator(room.cipher_factory("spectator"), out=out, color=False))
        await room.run(timeout=20)
        assert room.bus.delivered == 8
        assert len(out.getvalue().strip().splitlines()) == 8

    asyncio.run(go())


def test_encryption_seam_hides_messages_from_keyless_parties():
    async def go():
        keyholders = {"A", "B", "C"}  # agents can read; spectator cannot
        room = fast_room(MockBrain(seed=5), max_messages=6, cipher_factory=lambda o: ToyCipher(o, keyholders))
        out, log = io.StringIO(), io.StringIO()
        room.watch(Spectator(ToyCipher("spectator", keyholders), out=out, color=False, log=log))
        await room.run(timeout=20)

        lines = out.getvalue().strip().splitlines()
        assert len(lines) == 6 and all("[encrypted:" in l for l in lines)
        for raw in log.getvalue().splitlines():
            assert json.loads(raw)["cipher"] == "toy-xor"
        # ...but the agents themselves understood each other.
        assert any(len(a.history) > 1 for a in room.agents)
        assert all("TOY:" not in line.text for a in room.agents for line in a.history)

    asyncio.run(go())


def test_spectator_with_key_reads_everything():
    async def go():
        keyholders = {"A", "B", "C", "spectator"}
        room = fast_room(MockBrain(seed=5), max_messages=5, cipher_factory=lambda o: ToyCipher(o, keyholders))
        out = io.StringIO()
        room.watch(Spectator(ToyCipher("spectator", keyholders), out=out, color=False))
        await room.run(timeout=20)
        assert "[encrypted:" not in out.getvalue()

    asyncio.run(go())


def test_agent_falls_back_to_broadcast_for_unknown_recipient():
    async def go():
        room = fast_room(MockBrain(), max_messages=5)
        seen = []
        room.watch(seen.append)
        assert await room.agents[0].say(room, "Nobody", "hello?")
        assert seen[0].recipient == BROADCAST

    asyncio.run(go())


def test_claude_brain_turns_refusal_into_listen():
    class FakeMessages:
        def __init__(self, response):
            self.response, self.kwargs = response, None

        async def parse(self, **kwargs):
            self.kwargs = kwargs
            return self.response

    brain = ClaudeBrain.__new__(ClaudeBrain)
    brain.model, brain.effort = "claude-opus-5-5", "low"
    brain._anthropic = SimpleNamespace(RateLimitError=type("RLE", (Exception,), {}))

    refused = FakeMessages(SimpleNamespace(stop_reason="refusal", parsed_output=None))
    brain.client = SimpleNamespace(beta=SimpleNamespace(messages=refused))
    d = asyncio.run(brain.decide("A", "a", ["B"], "t", [Line("B", "everyone", "hey")]))
    assert d.action == "listen"
    assert refused.kwargs["output_format"] is Decision
    assert "B: hey" in refused.kwargs["messages"][0]["content"]

    ok = FakeMessages(SimpleNamespace(stop_reason="end_turn", parsed_output=Decision(action="speak", to="B", message="yo")))
    brain.client = SimpleNamespace(beta=SimpleNamespace(messages=ok))
    assert asyncio.run(brain.decide("A", "a", ["B"], "t", [])).message == "yo"
