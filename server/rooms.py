"""Rooms, lobby and match flow for online Kill Your Neighbor.

No networking in here: a "client" is any object with `async send(dict)` and `async close()`.

PRIVACY: everything a player, a table screen or a CPU learns about the game goes through
Room.build_state(viewer, since) (or Room._lobby_msg). It only ever includes that seat's own hand and
public facts, via the engine's Game.view()/view_events(). Tokens are sent once, to their owner, in
"hello", and never in any broadcast.
"""
import asyncio
import hmac
import os
import random
import re
import secrets
import sys
import time
import unicodedata
from dataclasses import dataclass

# the rules engine, CPU logic and constants live in the game repo root, one folder up
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))

from engine import IllegalAction, describe_event, new_game, redact  # noqa: E402
from cpu import choose_action  # noqa: E402
from settings import LOSING_SCORE, MAX_PLAYERS, MIN_PLAYERS, scoreHand  # noqa: E402

CODE_ALPHABET = "ABCDEFGHJKLMNPQRSTUVWXYZ"   # no I or O: they look like 1 and 0
RANDOM_CODE_LEN = 4
CUSTOM_CODE_RE = re.compile(r"[A-Z0-9]+(?:-[A-Z0-9]+)*")
CUSTOM_CODE_MIN, CUSTOM_CODE_MAX = 6, 20     # longer than any random code, so the two can never collide
NAME_MAX = 16
LOSING_MIN, LOSING_MAX = 50, 1000          # range a host may pick for the match losing score
DECKS_MIN, DECKS_MAX = 1, 8                # decks a host may shuffle together (more decks, more penalty cards)
NOT_OPEN = "No open game with that code (it may be full or already started)."


class RoomError(Exception):
    """A problem to show the player; never a crash."""


@dataclass
class Config:
    cpu_delay: float = 0.9        # pause before a CPU / autopilot move so humans can follow along
    grace: float = 45.0           # how long a disconnected player's turn waits before autopilot
    room_idle: float = 2 * 3600   # a room with no activity this long is closed
    room_empty: float = 600.0     # a room with nobody connected this long is closed
    max_rooms: int = 50
    max_watchers: int = 8
    msg_limit: int = 40           # messages per 10 seconds per connection (a human never gets near this)


def random_code(taken=()):
    while True:
        code = "".join(secrets.choice(CODE_ALPHABET) for _ in range(RANDOM_CODE_LEN))
        if code not in taken:
            return code


def normalize_code(raw):
    if not isinstance(raw, str):
        raise RoomError("Enter a game code.")
    return re.sub(r"\s+", "", raw).upper()


def validate_custom_code(code):
    if not (CUSTOM_CODE_MIN <= len(code) <= CUSTOM_CODE_MAX) or not CUSTOM_CODE_RE.fullmatch(code):
        raise RoomError(f"A custom code is {CUSTOM_CODE_MIN}-{CUSTOM_CODE_MAX} letters or numbers "
                        f"(dashes allowed between them).")


def check_decks(value):
    if not isinstance(value, int) or isinstance(value, bool) or not DECKS_MIN <= value <= DECKS_MAX:
        raise RoomError(f"The number of decks must be a whole number from {DECKS_MIN} to {DECKS_MAX}.")


def check_losing_score(value):
    if not isinstance(value, int) or isinstance(value, bool) or not LOSING_MIN <= value <= LOSING_MAX:
        raise RoomError(f"The losing score must be a whole number from {LOSING_MIN} to {LOSING_MAX}.")


def clean_name(raw):
    if not isinstance(raw, str):
        raise RoomError("Enter a name.")
    text = "".join(ch for ch in raw if unicodedata.category(ch)[0] != "C")
    text = re.sub(r"\s+", " ", text).strip()[:NAME_MAX].strip()
    if not text:
        raise RoomError("Enter a name.")
    return text


class Player:
    def __init__(self, name):
        self.name = name
        self.token = secrets.token_urlsafe(18)
        self.client = None
        self.host = False
        self.seat = None
        self.autopilot = False
        self.gone_at = None

    @property
    def connected(self):
        return self.client is not None


class Room:
    def __init__(self, code, cfg, rng=None, on_empty=None):
        self.code = code
        self.cfg = cfg
        self.rng = rng or random.Random()
        self.on_empty = on_empty
        self.players = []
        self.watchers = []
        self.cpus = 0
        self.startEffects = True
        self.losingScore = LOSING_SCORE
        self.decks = DECKS_MIN
        self.stage = "lobby"        # lobby | round | round_over | match_over
        self.game = None
        self.names = []             # per seat, humans first then CPUs
        self.isCpu = []
        self.humanAt = {}           # seat -> Player
        self.totals = []
        self.wins = []
        self.roundNo = 0
        self.roundPoints = None
        self.losers = []
        self.matchWinners = []
        self.lock = asyncio.Lock()
        self._wake = asyncio.Event()
        self._driver = None
        self._cursor = 0
        self.touched = time.monotonic()
        self.empty_since = None
        self.closed = False

    # ------------------------------------------------------------ plumbing

    def _touch(self):
        self.touched = time.monotonic()

    async def _send(self, client, msg):
        try:
            await client.send(msg)
        except Exception:
            pass    # a dead socket is cleaned up by the server's disconnect handler

    def _attach(self, player, client):
        player.client = client
        player.gone_at = None
        player.autopilot = False
        client.room, client.player, client.watching = self, player, False

    def _host(self):
        return next((p for p in self.players if p.host), None)

    def _need_host(self, player):
        if not player.host:
            raise RoomError("Only the host can do that.")

    def _unique_name(self, name):
        taken = {p.name.lower() for p in self.players}
        candidate, n = name, 1
        while candidate.lower() in taken:
            n += 1
            suffix = f" {n}"
            candidate = name[:NAME_MAX - len(suffix)] + suffix
        return candidate

    def _ensure_host(self):
        if self.players and self._host() is None:
            new = next((p for p in self.players if p.connected), self.players[0])
            new.host = True

    def player_by_token(self, token):
        if not isinstance(token, str):
            return None
        for p in self.players:
            if hmac.compare_digest(p.token, token):
                return p
        return None

    def connected_count(self):
        return sum(p.connected for p in self.players) + len(self.watchers)

    # --------------------------------------------------------------- joining

    async def join(self, name, client):
        async with self.lock:
            if self.stage != "lobby" or len(self.players) + self.cpus >= MAX_PLAYERS:
                raise RoomError(NOT_OPEN)
            player = Player(self._unique_name(clean_name(name)))
            player.host = not self.players
            self.players.append(player)
            self._attach(player, client)
            self._touch()
            await self._send(client, self._hello(player))
            await self._send_lobby()
            return player

    async def rejoin(self, token, client):
        async with self.lock:
            player = self.player_by_token(token)
            if player is None:
                raise RoomError("That seat is no longer available.")
            old = player.client
            self._attach(player, client)
            self._touch()
            if old is not None and old is not client:
                await self._send(old, {"t": "replaced"})
                await old.close()
            await self._send(client, self._hello(player))
            if self.stage == "lobby":
                await self._send_lobby()
            else:
                await self._send(client, self.build_state(player.seat, 0))
                await self._send_presence()
            self._wake.set()
            return player

    async def watch(self, client):
        async with self.lock:
            if len(self.watchers) >= self.cfg.max_watchers:
                raise RoomError("Too many screens are watching this game.")
            self.watchers.append(client)
            client.room, client.player, client.watching = self, None, True
            await self._send(client, {"t": "watching", "code": self.code})
            if self.stage == "lobby":
                await self._send(client, self._lobby_msg(None))
            else:
                await self._send(client, self.build_state(None, 0))

    async def disconnect(self, client):
        async with self.lock:
            if client.watching:
                if client in self.watchers:
                    self.watchers.remove(client)
                return
            player = client.player
            if player is None or player.client is not client:
                return      # already replaced by a newer connection
            player.client = None
            player.gone_at = time.monotonic()
            if self.stage == "lobby":
                await self._send_lobby()
            else:
                await self._send_presence()
            self._wake.set()

    # ---------------------------------------------------------- lobby actions

    async def configure(self, player, cpus=None, startEffects=None, losingScore=None, decks=None):
        async with self.lock:
            self._need_host(player)
            if self.stage != "lobby":
                raise RoomError("Settings are locked once the game starts.")
            if cpus is not None:
                if not isinstance(cpus, int) or isinstance(cpus, bool) or cpus < 0:
                    raise RoomError("CPU count must be 0 or more.")
                if len(self.players) + cpus > MAX_PLAYERS:
                    raise RoomError(f"A table seats at most {MAX_PLAYERS} players.")
                self.cpus = cpus
            if startEffects is not None:
                if not isinstance(startEffects, bool):
                    raise RoomError("Bad setting.")
                self.startEffects = startEffects
            if losingScore is not None:
                check_losing_score(losingScore)
                self.losingScore = losingScore
            if decks is not None:
                check_decks(decks)
                self.decks = decks
            self._touch()
            await self._send_lobby()

    async def kick(self, player, seat):
        async with self.lock:
            self._need_host(player)
            target = self._player_for(seat)
            if target is None or target is player:
                raise RoomError("Pick another player to remove.")
            await self._remove(target, "You were removed by the host.")

    async def leave(self, player):
        async with self.lock:
            await self._remove(player, None)

    def _player_for(self, seat):
        if not isinstance(seat, int) or isinstance(seat, bool):
            return None
        if self.stage == "lobby":
            return self.players[seat] if 0 <= seat < len(self.players) else None
        return self.humanAt.get(seat)

    async def _remove(self, target, reason):
        """Take a human out. In the lobby the seat disappears; mid-game a CPU takes it over."""
        self._touch()
        client = target.client
        target.client = None
        if target in self.players:
            self.players.remove(target)
        target.token = secrets.token_urlsafe(18)    # the old token can never rejoin
        if self.stage != "lobby" and target.seat is not None:
            self.humanAt.pop(target.seat, None)
            self.isCpu[target.seat] = True
            self.names[target.seat] = f"{self.names[target.seat]} (CPU)"
        was_host = target.host
        target.host = False
        if client is not None:
            if reason:
                await self._send(client, {"t": "kicked", "msg": reason})
            else:
                await self._send(client, {"t": "left"})
            client.room, client.player = None, None
            await client.close()
        if was_host:
            self._ensure_host()
        if not self.players:
            await self._close("Everyone left.")
            return
        if self.stage == "lobby":
            await self._send_lobby()
        else:
            await self._send_presence()
        self._wake.set()

    # ------------------------------------------------------------ match flow

    async def start(self, player):
        async with self.lock:
            self._need_host(player)
            if self.stage != "lobby":
                raise RoomError("The game has already started.")
            total = len(self.players) + self.cpus
            if total < MIN_PLAYERS:
                raise RoomError(f"Need at least {MIN_PLAYERS} players. Add a CPU or wait for friends.")
            if total > MAX_PLAYERS:
                raise RoomError(f"A table seats at most {MAX_PLAYERS} players.")
            for i, p in enumerate(self.players):
                p.seat = i
            self.names = [p.name for p in self.players] + [f"CPU {i + 1}" for i in range(self.cpus)]
            self.isCpu = [False] * len(self.players) + [True] * self.cpus
            self.humanAt = {p.seat: p for p in self.players}
            self.totals = [0] * total
            self.wins = [0] * total
            self.roundNo = 0
            await self._new_round()

    async def next_round(self, player):
        async with self.lock:
            self._need_host(player)
            if self.stage != "round_over":
                raise RoomError("The round isn't over yet.")
            await self._new_round()

    async def rematch(self, player):
        async with self.lock:
            self._need_host(player)
            if self.stage != "match_over":
                raise RoomError("The match isn't over yet.")
            self.stage = "lobby"
            self.game = None
            for p in self.players:
                p.seat = None
            self.humanAt = {}
            self._touch()
            await self._send_lobby()

    async def act(self, player, action):
        async with self.lock:
            if self.stage != "round" or player.seat is None:
                raise RoomError("No round is in progress.")
            try:
                self.game.apply(player.seat, action)
            except IllegalAction as e:
                raise RoomError(str(e))
            self._touch()
            await self._after_apply()
            self._wake.set()

    async def _new_round(self):
        self.game = new_game(len(self.names), self.decks, self.startEffects, self.rng)
        self.stage = "round"
        self.roundNo += 1
        self.roundPoints = None
        self.losers, self.matchWinners = [], []
        self._cursor = 0
        self._touch()
        await self._broadcast_state()
        if self._driver is None or self._driver.done():
            self._driver = asyncio.create_task(self._drive())
        self._wake.set()

    async def _after_apply(self):
        if self.game.phase == "over":
            self._finish_round()
        await self._broadcast_state()

    def _finish_round(self):
        points = [scoreHand(h) for h in self.game.hands]
        for seat, pts in enumerate(points):
            self.totals[seat] += pts
        self.wins[self.game.winner] += 1
        self.roundPoints = points
        self.losers = [s for s, t in enumerate(self.totals) if t >= self.losingScore]
        if self.losers:
            low = min(self.totals)
            self.matchWinners = [s for s, t in enumerate(self.totals) if t == low]
            self.stage = "match_over"
        else:
            self.stage = "round_over"

    async def _drive(self):
        """Plays CPU seats, and human seats whose player has been gone past the grace period."""
        try:
            while not self.closed:
                if self.stage != "round":
                    self._wake.clear()
                    await self._wake.wait()
                    continue
                game = self.game
                seat = game.turn
                player = self.humanAt.get(seat)
                if player is not None and not player.autopilot:
                    self._wake.clear()
                    if player.connected:
                        await self._wake.wait()
                    else:
                        try:
                            await asyncio.wait_for(self._wake.wait(), self.cfg.grace)
                        except asyncio.TimeoutError:
                            if self.humanAt.get(game.turn) is player and not player.connected:
                                player.autopilot = True
                    continue
                await asyncio.sleep(self.cfg.cpu_delay)
                async with self.lock:
                    if self.stage != "round" or game is not self.game or game.turn != seat:
                        continue
                    try:
                        game.apply(seat, choose_action(game.view(seat)))
                    except IllegalAction:
                        game.apply(seat, {"type": "draw"})   # never stall the table on a bad CPU pick
                    self._touch()
                    await self._after_apply()
        except asyncio.CancelledError:
            raise

    # ------------------------------------------------------ what gets sent out

    def _hello(self, player):
        return {"t": "hello", "code": self.code, "token": player.token,
                "seat": player.seat, "host": player.host, "name": player.name}

    def _lobby_msg(self, player):
        return {
            "t": "lobby", "code": self.code,
            "players": [{"seat": i, "name": p.name, "host": p.host, "connected": p.connected}
                        for i, p in enumerate(self.players)],
            "cpus": self.cpus, "startEffects": self.startEffects,
            "losingScore": self.losingScore, "losingMin": LOSING_MIN, "losingMax": LOSING_MAX,
            "decks": self.decks, "decksMin": DECKS_MIN, "decksMax": DECKS_MAX,
            "minPlayers": MIN_PLAYERS, "maxPlayers": MAX_PLAYERS,
            "you": None if player is None else {"seat": self.players.index(player), "host": player.host},
        }

    async def _send_lobby(self):
        for p in list(self.players):
            if p.client:
                await self._send(p.client, self._lobby_msg(p))
        for w in list(self.watchers):
            await self._send(w, self._lobby_msg(None))

    def build_state(self, viewer, since):
        """The ONLY place game data is packaged for a recipient. viewer: a seat number, or None for a
        shared table screen. Contains that seat's own hand and public facts, nothing else."""
        g = self.game
        events = g.view_events(viewer, since)
        name = self.names.__getitem__
        return {
            "t": "state", "stage": self.stage, "code": self.code, "round": self.roundNo,
            "view": g.view(viewer),
            "names": list(self.names), "cpu": list(self.isCpu),
            "connected": [self.isCpu[s] is False and s in self.humanAt and self.humanAt[s].connected
                          for s in range(len(self.names))],
            "totals": list(self.totals), "wins": list(self.wins), "losingScore": self.losingScore,
            "startEffects": self.startEffects, "decks": self.decks,
            "roundPoints": self.roundPoints, "losers": list(self.losers),
            "matchWinners": list(self.matchWinners),
            "events": events,
            "lines": [describe_event(e, name, viewer) for e in events],
            "host": bool(viewer is not None and viewer in self.humanAt and self.humanAt[viewer].host),
        }

    async def _broadcast_state(self):
        since = self._cursor
        for p in list(self.players):
            if p.client and p.seat is not None:
                await self._send(p.client, self.build_state(p.seat, since))
        for w in list(self.watchers):
            await self._send(w, self.build_state(None, since))
        self._cursor = len(self.game.events)

    async def _send_presence(self):
        """Someone connected/disconnected/was replaced: refresh everyone's state with no new events."""
        since = len(self.game.events) if self.game else 0
        for p in list(self.players):
            if p.client and p.seat is not None:
                await self._send(p.client, self.build_state(p.seat, since))
        for w in list(self.watchers):
            await self._send(w, self.build_state(None, since))

    # ------------------------------------------------------------- housekeeping

    async def tick(self, now):
        """Called every few seconds. Returns True if the room should be removed."""
        async with self.lock:
            host = self._host()
            if host is not None and not host.connected and host.gone_at is not None \
                    and now - host.gone_at > self.cfg.grace \
                    and any(p.connected for p in self.players if p is not host):
                host.host = False
                self._ensure_host()
                if self.stage == "lobby":
                    await self._send_lobby()
                else:
                    await self._send_presence()
            if self.connected_count() == 0:
                if self.empty_since is None:
                    self.empty_since = now
            else:
                self.empty_since = None
            if self.empty_since is not None and now - self.empty_since > self.cfg.room_empty:
                return True
            return time.monotonic() - self.touched > self.cfg.room_idle

    async def close(self, reason):
        async with self.lock:
            await self._close(reason)

    async def _close(self, reason):
        if self.closed:
            return
        self.closed = True
        if self._driver is not None:
            self._driver.cancel()
        clients = [p.client for p in self.players if p.client] + list(self.watchers)
        for c in clients:
            await self._send(c, {"t": "closed", "msg": reason})
            c.room, c.player = None, None
            await c.close()
        self.players, self.watchers = [], []
        if self.on_empty:
            self.on_empty(self)
