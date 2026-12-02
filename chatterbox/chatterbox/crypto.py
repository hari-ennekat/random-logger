"""Pluggable encryption layer.

Every message is passed through a ``Cipher`` before it touches the bus and
after it leaves it:

    agent text --seal()--> Envelope.payload --(bus)--> open() --> agent text

Right now the only implementation is ``PlaintextCipher``, which does nothing.
To add real encryption later, write a class with the same two methods and pass
it to the Room. Each agent (and the spectator) gets its *own* cipher instance
from a factory, so per-agent key material fits naturally:

    class MyCipher:
        name = "x25519-chacha20poly1305"

        def __init__(self, owner: str, keyring: Keyring): ...

        def seal(self, sender, recipient, plaintext, aad) -> bytes: ...
        def open(self, sender, recipient, ciphertext, aad) -> bytes: ...

    room = Room(..., cipher_factory=lambda owner: MyCipher(owner, keyring))

Design notes for whoever adds it:
  * ``recipient`` is an agent name for DMs or ``BROADCAST`` ("*") for the room,
    so you can use pairwise keys for DMs and a group key for broadcasts.
  * ``aad`` is the envelope's routing metadata; pass it to your AEAD so a
    message can't be re-addressed or replayed under a different id.
  * ``open`` must raise ``DecryptionError`` when it can't decrypt (wrong key,
    tampered payload). Agents ignore such messages; the spectator shows them as
    locked. That is how "the spectator only sees what it has keys for" works.
"""

from __future__ import annotations

from typing import Callable, Protocol


class DecryptionError(Exception):
    """Raised when a payload can't be opened by this cipher instance."""


class Cipher(Protocol):
    name: str

    def seal(self, sender: str, recipient: str, plaintext: bytes, aad: bytes) -> bytes: ...

    def open(self, sender: str, recipient: str, ciphertext: bytes, aad: bytes) -> bytes: ...


# Called with the owner's name ("Alice", ..., or "spectator"); returns that
# owner's cipher instance.
CipherFactory = Callable[[str], Cipher]


class PlaintextCipher:
    """No encryption. Bytes in, same bytes out."""

    name = "plaintext"

    def __init__(self, owner: str = "") -> None:
        self.owner = owner

    def seal(self, sender: str, recipient: str, plaintext: bytes, aad: bytes) -> bytes:
        return plaintext

    def open(self, sender: str, recipient: str, ciphertext: bytes, aad: bytes) -> bytes:
        return ciphertext
