"""Saved "take your time" games: one JSON file per game, so they survive restarts and long pauses.

Each file holds every hand and every player's private token, so it is exactly as sensitive as the
server's memory: the directory is created private (0700) and files are 0600. Writes go to a temp file
that is then renamed over the old one, so a crash in mid-write can never leave a half-written game.
"""
import json
import os
import re
import sys

SAFE_NAME = re.compile(r"[A-Z0-9]+(?:-[A-Z0-9]+)*")


class Store:
    def __init__(self, path):
        self.path = os.path.abspath(path)
        os.makedirs(self.path, mode=0o700, exist_ok=True)
        os.chmod(self.path, 0o700)

    def _file(self, code):
        if not isinstance(code, str) or not SAFE_NAME.fullmatch(code):
            raise ValueError("unsafe game code")
        return os.path.join(self.path, code + ".json")

    def save(self, code, data):
        target = self._file(code)
        tmp = target + ".tmp"
        fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump(data, f, separators=(",", ":"))
            f.flush()
            os.fsync(f.fileno())
        os.replace(tmp, target)

    def delete(self, code):
        try:
            os.remove(self._file(code))
        except FileNotFoundError:
            pass

    def load_all(self):
        """Every saved game that can be read. A damaged file is reported and skipped, never fatal."""
        found = []
        for name in sorted(os.listdir(self.path)):
            if not name.endswith(".json"):
                continue
            full = os.path.join(self.path, name)
            try:
                with open(full, encoding="utf-8") as f:
                    data = json.load(f)
                if not isinstance(data, dict) or data.get("code") + ".json" != name:
                    raise ValueError("name does not match its game code")
                found.append(data)
            except (OSError, ValueError, TypeError) as e:
                print(f"kyn: skipping unreadable saved game {name}: {e}", file=sys.stderr)
        return found
