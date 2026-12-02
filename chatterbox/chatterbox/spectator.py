"""You. A read-only tap on the bus that pretty-prints everything."""

from __future__ import annotations

import sys
import time
from typing import IO

from .crypto import Cipher, DecryptionError
from .envelope import Envelope

COLORS = ["\033[96m", "\033[95m", "\033[93m", "\033[92m", "\033[94m", "\033[91m", "\033[97m"]
DIM, BOLD, RESET = "\033[2m", "\033[1m", "\033[0m"


class Spectator:
    def __init__(
        self,
        cipher: Cipher,
        out: IO[str] = sys.stdout,
        color: bool = True,
        show_wire: bool = False,
        log: IO[str] | None = None,
    ) -> None:
        self.cipher = cipher
        self.out = out
        self.color = color
        self.show_wire = show_wire
        self.log = log
        self._palette: dict[str, str] = {}
        self.seen = 0

    def _c(self, code: str) -> str:
        return code if self.color else ""

    def _name(self, name: str) -> str:
        if name not in self._palette:
            self._palette[name] = COLORS[len(self._palette) % len(COLORS)]
        return f"{self._c(BOLD)}{self._c(self._palette[name])}{name}{self._c(RESET)}"

    def __call__(self, env: Envelope) -> None:
        self.seen += 1
        if self.log:
            self.log.write(env.to_json() + "\n")
            self.log.flush()

        try:
            text = self.cipher.open(env.sender, env.recipient, env.payload, env.aad()).decode()
        except (DecryptionError, UnicodeDecodeError):
            text = f"{self._c(DIM)}[encrypted: {len(env.payload)} bytes, no key]{self._c(RESET)}"

        stamp = time.strftime("%H:%M:%S", time.localtime(env.ts))
        head = f"{self._c(DIM)}{stamp}{self._c(RESET)} {self._name(env.sender)}"
        if not env.is_broadcast:
            head += f" {self._c(DIM)}whispers to{self._c(RESET)} {self._name(env.recipient)}"
            text = f"{self._c(DIM)}{text}{self._c(RESET)}"
        print(f"{head}: {text}", file=self.out, flush=True)
        if self.show_wire:
            print(f"{self._c(DIM)}    wire: {env.to_json()}{self._c(RESET)}", file=self.out, flush=True)
