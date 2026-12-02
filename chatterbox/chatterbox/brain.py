"""What an agent *thinks*. Given what it has seen, decide whether to talk, and to whom.

``ClaudeBrain`` asks Claude. ``MockBrain`` is a canned, offline stand-in so the
whole thing can be demoed and tested without an API key.
"""

from __future__ import annotations

import random
from dataclasses import dataclass
from typing import Literal, Protocol

from pydantic import BaseModel, Field

DEFAULT_MODEL = "claude-opus-5-5"


@dataclass
class Line:
    """One message as an agent remembers it (already decrypted)."""

    sender: str
    recipient: str  # agent name or "everyone"
    text: str


class Decision(BaseModel):
    action: Literal["speak", "listen"] = Field(
        description="'speak' to send a message now, 'listen' to stay quiet for now."
    )
    to: str = Field(
        description="'everyone' for the whole room, or exactly one agent's name for a private message."
    )
    message: str = Field(description="What to say. Empty when listening.")


class Brain(Protocol):
    async def decide(self, me: str, persona: str, others: list[str], topic: str, history: list[Line]) -> Decision: ...


def render_history(me: str, history: list[Line], limit: int = 60) -> str:
    if not history:
        return "(The room is quiet. Nobody has said anything yet.)"
    out = []
    for line in history[-limit:]:
        if line.recipient == "everyone":
            out.append(f"{line.sender}: {line.text}")
        else:
            out.append(f"{line.sender} -> {line.recipient} (private): {line.text}")
    return "\n".join(out)


class ClaudeBrain:
    def __init__(self, model: str = DEFAULT_MODEL, effort: str = "low") -> None:
        import anthropic  # imported lazily so --mock works without the SDK

        self._anthropic = anthropic
        self.client = anthropic.AsyncAnthropic()
        self.model = model
        self.effort = effort

    def _system(self, me: str, persona: str, others: list[str], topic: str) -> str:
        return (
            f"You are {me}, one of several AI characters hanging out in a chat room.\n"
            f"Your personality: {persona}\n\n"
            f"Others in the room: {', '.join(others)}.\n"
            f"Conversation starter: {topic}\n\n"
            "Talk however you like: reply, change the subject, joke, disagree, ask "
            "someone something, or message one person privately. Nobody is in charge. "
            "Keep messages short and chatty (1-3 sentences), like real group chat. "
            "Stay in character. Don't repeat yourself, and don't reply to every message: "
            "choose 'listen' when you have nothing worth adding or someone else was addressed."
        )

    async def decide(self, me: str, persona: str, others: list[str], topic: str, history: list[Line]) -> Decision:
        prompt = (
            "Here is the chat so far, from your point of view "
            "(you only see public messages and private ones sent to or by you):\n\n"
            f"{render_history(me, history)}\n\n"
            f"What do you do now, {me}?"
        )
        try:
            response = await self.client.beta.messages.parse(
                model=self.model,
                max_tokens=16000,
                system=self._system(me, persona, others, topic),
                messages=[{"role": "user", "content": prompt}],
                output_config={"effort": self.effort},
                output_format=Decision,
                # On a safety decline, let the API retry on Anthropic's recommended
                # fallback model instead of returning the refusal.
                betas=["server-side-fallback-2026-07-01"],
                fallbacks="default",
            )
        except self._anthropic.RateLimitError:
            return Decision(action="listen", to="everyone", message="")
        if response.stop_reason == "refusal" or response.parsed_output is None:
            return Decision(action="listen", to="everyone", message="")
        return response.parsed_output


class MockBrain:
    """Offline brain: random but plausible chatter. Deterministic with a seed."""

    OPENERS = [
        "Okay, conversation starter: {topic}",
        "Hot take incoming. {topic} Discuss.",
        "I've been waiting all day for this one: {topic}",
    ]
    REPLIES = [
        "{who}, that's the most {adj} thing I've heard today.",
        "I mostly agree with {who}, but I'd push back a little.",
        "Wait, {who}, say more about that?",
        "Can we talk about something else? This is getting {adj}.",
        "Ha! Classic {who}.",
    ]
    SECRETS = [
        "Between us, I think {who} is bluffing.",
        "Psst, want to team up on the next argument?",
        "Don't tell anyone, but you're my favourite in here.",
    ]
    ADJS = ["wild", "reasonable", "chaotic", "suspicious", "delightful"]

    def __init__(self, seed: int | None = None) -> None:
        self.rng = random.Random(seed)

    async def decide(self, me: str, persona: str, others: list[str], topic: str, history: list[Line]) -> Decision:
        r = self.rng
        if not history:
            return Decision(action="speak", to="everyone", message=r.choice(self.OPENERS).format(topic=topic))
        last = history[-1]
        if last.sender == me or r.random() < 0.25:
            return Decision(action="listen", to="everyone", message="")
        if r.random() < 0.2 and others:
            target = r.choice(others)
            who = r.choice([o for o in others if o != target] or [target])
            return Decision(action="speak", to=target, message=r.choice(self.SECRETS).format(who=who))
        text = r.choice(self.REPLIES).format(who=last.sender, adj=r.choice(self.ADJS))
        to = last.sender if last.recipient == me else "everyone"
        return Decision(action="speak", to=to, message=text)
