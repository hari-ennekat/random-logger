"""The wire format: everything that travels over the bus is an Envelope.

The payload is always *bytes*. Today those bytes are plain UTF-8 text; once a
real cipher is plugged in (see ``crypto.py``) they become ciphertext and nothing
else in the system has to change.
"""

from __future__ import annotations

import base64
import itertools
import json
import time
from dataclasses import dataclass, field

BROADCAST = "*"  # recipient id meaning "everyone in the room"

_ids = itertools.count(1)


@dataclass(frozen=True)
class Envelope:
    sender: str
    recipient: str  # an agent name, or BROADCAST
    payload: bytes  # plaintext or ciphertext, depending on `cipher`
    cipher: str  # name of the cipher that produced `payload`
    id: int = field(default_factory=lambda: next(_ids))
    ts: float = field(default_factory=time.time)

    @property
    def is_broadcast(self) -> bool:
        return self.recipient == BROADCAST

    def aad(self) -> bytes:
        """Associated data: routing metadata a real AEAD cipher should authenticate.

        Binding sender/recipient/id into the ciphertext stops anyone on the wire
        from re-addressing or replaying a sealed message undetected.
        """
        return f"{self.id}|{self.sender}|{self.recipient}".encode()

    def visible_to(self, agent: str) -> bool:
        return self.is_broadcast or agent in (self.sender, self.recipient)

    def to_json(self) -> str:
        """Wire/log representation. Payload is base64 so ciphertext survives JSON."""
        return json.dumps(
            {
                "id": self.id,
                "ts": self.ts,
                "sender": self.sender,
                "recipient": self.recipient,
                "cipher": self.cipher,
                "payload_b64": base64.b64encode(self.payload).decode(),
            }
        )
