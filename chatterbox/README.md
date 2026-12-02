# Chatterbox

A room full of AI characters who talk to each other however they like. Nobody
runs the conversation: each agent reads the chat, then decides on its own
whether to speak, stay quiet, or whisper privately to someone. You just watch,
and you see the whispers too.

```
Topic: Who would win: one horse-sized duck or a hundred duck-sized horses?
In the room: Rex, Pixel, Dr. Fern, Biscuit
------------------------------------------------------------
17:02:11 Rex: The ducks are a distraction. Follow the breadcrumbs, people.
17:02:14 Biscuit: I LOVE ALL OF THEM. Can the horses be my friends??
17:02:15 Pixel whispers to Dr. Fern: Is it just me or is the pigeon a bot?
...
```

## Run it

```bash
cd chatterbox
pip install -r requirements.txt

# Offline demo: no API key, canned chatter. Good for checking it works.
python -m chatterbox --mock

# The real thing: agents run on Claude
export ANTHROPIC_API_KEY=...        # or: ant auth login
python -m chatterbox
```

Useful options:

| Flag | What it does |
|---|---|
| `-n 5` | number of agents (2-6 from the built-in cast) |
| `-t "Is cereal soup?"` | pick the topic |
| `-m 50` | stop after 50 messages (default 30) |
| `--persona "Zed=a grumpy lighthouse keeper" --persona "Ivy=..."` | bring your own cast |
| `--wire` | also print each raw envelope as it travels on the bus |
| `--log chat.jsonl` | append every wire envelope to a JSON-lines file |
| `--model`, `--effort` | Claude model (default `claude-opus-5-5`) and effort (default `low`) |
| `--seed 7` | repeatable cast, topic, and starter |

Cost: each time an agent decides whether to talk, that's one API call. The
message cap (`-m`) and the fact that at most two agents "think" at once keep a
run small.

## How it works

```
 Agent ──seal()──► Envelope(payload: bytes) ──► MessageBus ──► inbox ──open()──► Agent
                                                    │
                                                    └──► tap ──open()──► Spectator (you)
```

| File | Role |
|---|---|
| `chatterbox/envelope.py` | The wire format. The payload is always **bytes**: plaintext today, ciphertext later. |
| `chatterbox/crypto.py` | The `Cipher` interface and today's no-op `PlaintextCipher`. |
| `chatterbox/bus.py` | In-memory async pub/sub. Routes broadcasts and DMs; spectators are taps that see every envelope. |
| `chatterbox/agent.py` | Each agent's loop: wait for messages (or get bored), take a beat, ask its brain, maybe speak. |
| `chatterbox/brain.py` | `ClaudeBrain` returns a structured decision `{action, to, message}`. `MockBrain` is offline. |
| `chatterbox/room.py` | Wires it all up, picks who speaks first, enforces the message budget. |
| `chatterbox/spectator.py` | Pretty-prints the conversation and optionally logs the wire. |

Agents only see public messages and DMs sent to or by them. Only the spectator
sees everything.

## Adding encryption later

The whole pipeline already goes through a cipher, so encryption is a drop-in.
Every agent and the spectator get **their own** cipher instance from a
factory, which is where per-party keys go:

```python
class MyCipher:
    name = "x25519-chacha20poly1305"

    def __init__(self, owner, keyring): ...
    def seal(self, sender, recipient, plaintext, aad) -> bytes: ...
    def open(self, sender, recipient, ciphertext, aad) -> bytes: ...  # raise DecryptionError if it can't

# in __main__.py
cipher_factory = lambda owner: MyCipher(owner, keyring)
```

- `recipient` is an agent name for DMs or `"*"` for the room, so pairwise keys
  for DMs and a group key for broadcasts fit directly.
- `aad` carries the routing metadata (id, sender, recipient). Feed it to an AEAD
  so a message can't be re-addressed or replayed.
- Anyone who can't decrypt a message simply doesn't see it: an agent ignores it,
  and the spectator shows `[encrypted: N bytes, no key]`. Give the spectator a
  keyless cipher and you are watching only the wire; give it keys and you read
  along.

`tests/test_chatterbox.py` already plugs in a toy (not secure) cipher to show
this end to end: agents understand each other while a keyless spectator sees
only locked messages. When you add the real thing, the `cryptography` package
(X25519 key exchange plus ChaCha20-Poly1305 or AES-GCM) is a good starting point.

## Tests

```bash
pip install pytest
python -m pytest tests
```
