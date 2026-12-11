"""One-time transfer codes: move a person's profile and current games from one device to another.

On the device they are leaving, a person asks for a transfer code. The server checks the profile secret and every seat
token it is given, keeps them in memory (never on disk) under a short random code, and hands the code back. On the new
device they type the code; the server returns what was stored and forgets it. A code works once and expires after
TTL seconds. Because the contents are logins, the code is only ever held in memory and a restart discards all of them.
"""
import secrets
import time

from profiles import ID_ALPHABET

CODE_LENGTH = 8
TTL = 600           # seconds a code stays valid
MAX_PENDING = 500   # stop issuing codes beyond this many outstanding ones


class Handoffs:
    def __init__(self, now=time.monotonic, ttl=TTL):
        self.now = now
        self.ttl = ttl
        self.pending = {}          # code -> (expires, payload)

    def _sweep(self):
        t = self.now()
        for code in [c for c, (exp, _) in self.pending.items() if exp <= t]:
            del self.pending[code]

    def create(self, payload):
        """Store payload and return its code, or None if too many are outstanding."""
        self._sweep()
        if len(self.pending) >= MAX_PENDING:
            return None
        while True:
            code = "".join(secrets.choice(ID_ALPHABET) for _ in range(CODE_LENGTH))
            if code not in self.pending:
                break
        self.pending[code] = (self.now() + self.ttl, payload)
        return code

    def claim(self, raw):
        """The payload for this code, removed so it cannot be used again; None if unknown, used or expired."""
        self._sweep()
        if not isinstance(raw, str):
            return None
        code = "".join(raw.split()).upper().replace("-", "")
        hit = self.pending.pop(code, None)
        return hit[1] if hit else None
