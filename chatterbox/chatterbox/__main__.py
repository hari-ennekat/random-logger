"""Run the room:  python -m chatterbox [options]"""

from __future__ import annotations

import argparse
import asyncio
import random
import sys

from .brain import DEFAULT_MODEL, ClaudeBrain, MockBrain
from .crypto import PlaintextCipher
from .personas import CAST, TOPICS
from .room import Character, Room
from .spectator import Spectator


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    p = argparse.ArgumentParser(prog="chatterbox", description="Spectate AI agents chatting freely.")
    p.add_argument("-n", "--agents", type=int, default=4, help=f"how many agents (2-{len(CAST)})")
    p.add_argument("-t", "--topic", help="conversation starter (default: random)")
    p.add_argument("-m", "--max-messages", type=int, default=30, help="stop after this many messages")
    p.add_argument("--timeout", type=float, default=600, help="stop after this many seconds")
    p.add_argument("--model", default=DEFAULT_MODEL, help="Claude model id")
    p.add_argument("--effort", default="low", choices=["low", "medium", "high", "xhigh", "max"])
    p.add_argument("--mock", action="store_true", help="offline mode: no API calls, canned chatter")
    p.add_argument("--seed", type=int, help="random seed (picks cast, topic, starter)")
    p.add_argument("--wire", action="store_true", help="also show the raw envelope on the wire")
    p.add_argument("--log", help="append every wire envelope as JSON lines to this file")
    p.add_argument("--no-color", action="store_true")
    p.add_argument(
        "--persona",
        action="append",
        default=[],
        metavar="NAME=DESCRIPTION",
        help="add your own character (repeatable); replaces the default cast",
    )
    return p.parse_args(argv)


async def main(argv: list[str] | None = None) -> None:
    args = parse_args(argv)
    rng = random.Random(args.seed)

    if args.persona:
        cast = [Character(*map(str.strip, s.split("=", 1))) for s in args.persona]
    else:
        cast = rng.sample(CAST, max(2, min(args.agents, len(CAST))))
    topic = args.topic or rng.choice(TOPICS)

    if args.mock:
        brain = MockBrain(seed=args.seed)
        idle, react = (1.0, 2.0), (0.1, 0.4)
    else:
        brain = ClaudeBrain(model=args.model, effort=args.effort)
        idle, react = (8.0, 15.0), (0.5, 2.0)

    cipher_factory = PlaintextCipher  # <- swap in a real cipher here later (see crypto.py)
    room = Room(
        cast,
        brain,
        topic,
        max_messages=args.max_messages,
        cipher_factory=cipher_factory,
        idle_range=idle,
        reaction_range=react,
        seed=args.seed,
    )

    log = open(args.log, "a") if args.log else None
    spectator = Spectator(
        cipher_factory("spectator"),
        color=not args.no_color and sys.stdout.isatty(),
        show_wire=args.wire,
        log=log,
    )
    room.watch(spectator)

    print(f"Topic: {topic}")
    print(f"In the room: {', '.join(c.name for c in cast)}")
    print(f"Mode: {'mock (offline)' if args.mock else args.model}  |  cipher: {room.agents[0].cipher.name}")
    print("-" * 60, flush=True)
    try:
        await room.run(timeout=args.timeout)
    finally:
        if log:
            log.close()
    print("-" * 60)
    print(f"{spectator.seen} messages. Show's over.")


if __name__ == "__main__":
    try:
        asyncio.run(main())
    except KeyboardInterrupt:
        print("\nYou left the room.")
