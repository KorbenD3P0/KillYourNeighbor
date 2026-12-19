"""Rooms, lobby and match flow for online Kill Your Neighbor.

No networking in here: a "client" is any object with `async send(dict)` and `async close()`.

PRIVACY: everything a player, a table screen or a CPU learns about the game goes through
Room.build_state(viewer, since) (or Room._lobby_msg). It only ever includes that seat's own hand and
public facts, via the engine's Game.view()/view_events(). Tokens are sent once, to their owner, in
"hello", and never in any broadcast.
"""
import asyncio
import collections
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

from engine import Game, IllegalAction, describe_event, new_game, redact  # noqa: E402
from cpu import choose_action  # noqa: E402
from settings import LOSING_SCORE, MAX_PLAYERS, MIN_PLAYERS, scoreHand  # noqa: E402

CODE_ALPHABET = "ABCDEFGHJKLMNPQRSTUVWXYZ"   # no I or O: they look like 1 and 0
RANDOM_CODE_LEN = 4
CUSTOM_CODE_RE = re.compile(r"[A-Z0-9]+(?:-[A-Z0-9]+)*")
CUSTOM_CODE_MIN, CUSTOM_CODE_MAX = 6, 20     # longer than any random code, so the two can never collide
NAME_MAX = 16
LOSING_MIN, LOSING_MAX = 50, 1000          # range a host may pick for the match losing score
DECKS_MIN, DECKS_MAX = 1, 8                # decks a host may shuffle together (more decks, more penalty cards)
TURN_LIMITS = (0, 12, 24, 72)              # hours a "take your time" player may take before a CPU plays the turn (0 = never)
CHAT_MAX = 200                             # characters in one chat message
CHAT_KEEP = 100                            # messages remembered per game (so a returning player can catch up)
CHAT_BURST, CHAT_WINDOW = 6, 10.0          # at most this many messages per player per this many seconds
EMOTES = ("clap", "wince", "toast", "laugh", "angel", "fire", "zzz", "gg")     # one-tap reactions; the clients draw them
EMOTE_BURST, EMOTE_WINDOW = 4, 8.0         # at most this many reactions per player per this many seconds
NOT_OPEN = "No open game with that code (it may be full or already started)."
SLOW_JOIN = ("That is a take-your-time game, so it can't be joined with the code. "
             "Ask the host for the invitation link and open it instead.")
BAD_INVITE = "That invitation isn't valid. It may already have been used; ask the host for a new link."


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
    slow_idle: float = 14 * 24 * 3600   # a "take your time" game nobody has touched this long is deleted
    cpu_forget: float = 0.2       # chance a CPU forgets to knock when it reaches 1 card
    callout_window: float = 4.0   # a CPU that forgot to knock waits this long before its next move, so people can call it out
    turn_hour: float = 3600.0     # seconds in one "hour" of a turn limit (tests shrink it)
    push_cooldown: float = 60.0   # at least this long between "your turn" notifications to the same person


MAX_DEVICES = 5     # phones registered per seat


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


def check_turn_limit(value):
    if value not in TURN_LIMITS or isinstance(value, bool) or not isinstance(value, int):
        raise RoomError("The turn limit must be off, 12 hours, 24 hours or 3 days.")


def check_seats(value, cpus):
    if not isinstance(value, int) or isinstance(value, bool) or not 1 <= value <= MAX_PLAYERS:
        raise RoomError(f"People seats must be a whole number from 1 to {MAX_PLAYERS}.")
    if value + cpus > MAX_PLAYERS:
        raise RoomError(f"A table seats at most {MAX_PLAYERS} players.")
    if value + cpus < MIN_PLAYERS:
        raise RoomError(f"Need at least {MIN_PLAYERS} players: add people seats or CPUs.")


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


def clean_chat(raw):
    """A chat line as plain text: control and direction-override characters removed, spaces collapsed."""
    if not isinstance(raw, str):
        raise RoomError("Type a message first.")
    text = "".join(ch for ch in raw if unicodedata.category(ch)[0] != "C")
    text = re.sub(r"\s+", " ", text).strip()[:CHAT_MAX].strip()
    if not text:
        raise RoomError("Type a message first.")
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
        self.chat_times = collections.deque()
        self.emote_times = collections.deque()
        self.muted = False          # the host silenced this player's chat
        self.profile = None         # id of the profile this person proved they own (see profiles.py), or None for a guest
        self.devices = []           # phone notification tokens registered for this seat (see push.py); saved with the game
        self.last_push = 0.0        # when this person was last sent a notification (monotonic), to avoid piling them up

    @property
    def connected(self):
        return self.client is not None


class Room:
    def __init__(self, code, cfg, rng=None, on_empty=None, mode="live", store=None, on_result=None, notify=None, on_round=None):
        self.code = code
        self.notify = notify        # async callable(room, player): tell an away player it is their turn (slow games only)
        self._turn_seen = None      # the seat whose turn we last considered notifying for
        self.on_result = on_result  # called once with a record of the match when it ends (profile history)
        self.on_round = on_round    # called once with a record of each finished round (profile stats), before on_result
        self.matchId = ""           # tells one match's rounds from the next one's at the same table (a rematch restarts round 1)
        self.mode = mode            # "live" (everyone online together) | "slow" (take your time)
        self.store = store
        self.turnLimit = 0          # slow mode: hours before a CPU plays an overdue turn (0 = wait forever)
        self.turnStart = None       # slow mode: wall-clock time the current turn began
        self.invites = {}           # slow mode: seat -> secret invite key, for seats nobody has claimed yet
        self.shareKey = None        # slow mode: one key that takes the next open seat, for a link to hand to a group
        self.takeovers = {}         # CPU seat -> secret key: a person who opens that link takes the seat over, hand and score included
        self.chat = []              # the last CHAT_KEEP messages: {"name", "text", "ts", "system"?}
        self.chatOff = False        # the host turned table chat off for everyone
        self.touched_wall = time.time()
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

    def _sync_share(self):
        """The group link exists exactly while some seat is open."""
        if not self.invites:
            self.shareKey = None
        elif self.shareKey is None:
            self.shareKey = secrets.token_urlsafe(18)

    def _sync_takeovers(self):
        """Once play has begun, every CPU seat has a takeover link; seats a person holds have none."""
        if self.stage == "lobby" or not self.isCpu:
            self.takeovers = {}
            return
        self.takeovers = {s: self.takeovers.get(s) or secrets.token_urlsafe(18)
                          for s, cpu in enumerate(self.isCpu) if cpu}

    def _touch(self):
        self.touched = time.monotonic()
        self.touched_wall = time.time()
        self._persist()

    def _persist(self):
        if self.mode == "slow" and self.store is not None and not self.closed and self.game is not None:
            try:
                self.store.save(self.code, self.to_dict())
            except OSError as e:     # keep playing from memory; the next successful save catches up
                if not getattr(self, "_save_warned", False):
                    self._save_warned = True
                    print(f"kyn: could not save game {self.code}: {e}", file=sys.stderr)

    def _turn_left(self):
        """Seconds until an overdue turn is played for a slow-mode player; None if there is no limit."""
        if self.mode != "slow" or not self.turnLimit or self.turnStart is None:
            return None
        return self.turnLimit * self.cfg.turn_hour - (time.time() - self.turnStart)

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

    def summary(self, player):
        """What a person's "My games" list shows about this game: public facts plus their own seat. No hands."""
        g = self.game
        seat = player.seat
        turn = g.turn if self.stage == "round" and g is not None else None
        return {
            "code": self.code, "stage": self.stage, "mode": self.mode, "round": self.roundNo,
            "names": list(self.names) if self.names else [p.name for p in self.players],
            "seat": seat, "host": player.host,
            "yourTurn": seat is not None and turn == seat,
            "turnName": None if turn is None else self.names[turn],
            "turnSecondsLeft": self._seconds_left(),
            "total": None if seat is None or not self.totals else self.totals[seat],
            "wins": None if seat is None or not self.wins else self.wins[seat],
            "losingScore": self.losingScore,
            "online": sum(p.connected for p in self.players),
        }

    def connected_count(self):
        return sum(p.connected for p in self.players) + len(self.watchers)

    # --------------------------------------------------------------- joining

    async def join(self, name, client):
        async with self.lock:
            if self.mode == "slow":
                raise RoomError(SLOW_JOIN)
            if self.stage != "lobby" or len(self.players) + self.cpus >= MAX_PLAYERS:
                raise RoomError(NOT_OPEN)
            player = Player(self._unique_name(clean_name(name)))
            player.host = not self.players
            self.players.append(player)
            self._attach(player, client)
            self._touch()
            await self._send(client, self._hello(player))
            await self._send_chat_log(client)
            await self._send_lobby()
            return player

    async def create_slow(self, name, client, seats, cpus, startEffects, losingScore, decks, turnLimit):
        """A "take your time" game starts at once: the host plays while the others have not arrived."""
        async with self.lock:
            check_seats(seats, cpus)
            self.mode = "slow"
            self.cpus, self.startEffects, self.losingScore = cpus, startEffects, losingScore
            self.decks, self.turnLimit = decks, turnLimit
            host = Player(clean_name(name))
            host.host, host.seat = True, 0
            self.players = [host]
            self.names = [host.name] + [f"Seat {i + 1}" for i in range(1, seats)] \
                + [f"CPU {i + 1}" for i in range(cpus)]
            self.isCpu = [False] * seats + [True] * cpus
            self.humanAt = {0: host}
            self.invites = {i: secrets.token_urlsafe(18) for i in range(1, seats)}
            self._sync_share()
            self.totals = [0] * (seats + cpus)
            self.wins = [0] * (seats + cpus)
            self.roundNo = 0
            self._attach(host, client)
            await self._send(client, self._hello(host))
            await self._send_chat_log(client)
            await self._new_round()
            return host

    async def claim(self, key, name, client):
        """Take a seat with a key the host handed out. An invitation key (slow games) takes an open seat; a
        takeover key (any game that has started) takes over a CPU seat, with its current hand, points and wins.
        Either works once; the player then holds a private token the host never sees."""
        async with self.lock:
            seat, takeover = None, False
            if isinstance(key, str):
                for s, k in self.invites.items():
                    if hmac.compare_digest(k, key):
                        seat = s
                if seat is None and self.shareKey and self.invites and hmac.compare_digest(self.shareKey, key):
                    seat = min(self.invites)        # the group link: next open seat, first come first served
                if seat is None and self.stage != "lobby":
                    for s, k in self.takeovers.items():
                        if self.isCpu[s] and hmac.compare_digest(k, key):
                            seat, takeover = s, True
            if seat is None:
                raise RoomError(BAD_INVITE)
            player = Player(self._unique_name(clean_name(name)))
            player.seat = seat
            if takeover:
                old_name = self.names[seat]
                del self.takeovers[seat]
                self.isCpu[seat] = False
                self._add_chat(None, f"{player.name} took over {old_name}'s seat.", system=True)
            else:
                del self.invites[seat]
                self._sync_share()
            self.players.append(player)
            self.humanAt[seat] = player
            self.names[seat] = player.name
            self._attach(player, client)
            self._touch()
            await self._send(client, self._hello(player))
            await self._send(client, self.build_state(seat, 0))
            await self._send_chat_log(client)
            await self._send_presence(except_client=client)
            if takeover:
                await self._broadcast_chat(self.chat[-1], except_client=client)
            self._wake.set()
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
            await self._send_chat_log(client)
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
            await self._send_chat_log(client)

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

    async def play_for(self, player):
        """Slow games: the host has a CPU play the current turn for someone who is not around."""
        async with self.lock:
            self._need_host(player)
            if self.mode != "slow" or self.stage != "round":
                raise RoomError("There is no turn to play.")
            seat, game = self.game.turn, self.game
            if self.isCpu[seat]:
                raise RoomError("A CPU is already playing that seat.")
            self._cpu_move(seat, forget=False)
            self._touch()
            await self._after_apply()
            self._wake.set()

    async def reissue(self, player, seat):
        """Slow games: the host takes back a seat (a lost link or phone) and gets a fresh invitation for it.
        The previous holder is signed out, and the seat shows as open to everyone until it is claimed."""
        async with self.lock:
            self._need_host(player)
            if seat == "share":
                if self.mode != "slow" or not self.invites:
                    raise RoomError("There is no group link to replace.")
                self.shareKey = secrets.token_urlsafe(18)    # the old group link stops working; seated players are untouched
                self._touch()
                await self._send_presence()
                return
            target = self.humanAt.get(seat) if isinstance(seat, int) and not isinstance(seat, bool) else None
            if self.mode != "slow" or target is None or target is player or self.stage == "lobby":
                raise RoomError("Pick another player's seat to reset.")
            client = target.client
            target.client = None
            if target in self.players:
                self.players.remove(target)
            target.token = secrets.token_urlsafe(18)
            del self.humanAt[seat]
            self.names[seat] = f"Seat {seat + 1}"
            self.invites[seat] = secrets.token_urlsafe(18)
            self._sync_share()
            self._touch()
            if client is not None:
                await self._send(client, {"t": "kicked", "msg": "The host reset your seat."})
                client.room, client.player = None, None
                await client.close()
            await self._send_presence()
            self._wake.set()

    async def kick(self, player, seat):
        async with self.lock:
            self._need_host(player)
            if self.mode == "slow" and seat in self.invites and not isinstance(seat, bool):
                del self.invites[seat]                      # an invitation nobody used: a CPU takes the seat
                self._sync_share()
                self.isCpu[seat] = True
                self.names[seat] = f"Seat {seat + 1} (CPU)"
                self._sync_takeovers()
                self._touch()
                await self._send_presence()
                self._wake.set()
                return
            target = self._player_for(seat)
            if target is None or target is player:
                raise RoomError("Pick another player to remove.")
            await self._remove(target, "You were removed by the host.")

    async def leave(self, player):
        async with self.lock:
            await self._remove(player, None)

    async def renew(self, player, seat):
        """The host replaces a CPU seat's takeover link (say it went to the wrong chat); the old one stops working."""
        async with self.lock:
            self._need_host(player)
            if self.stage == "lobby" or not isinstance(seat, int) or isinstance(seat, bool) \
                    or seat not in self.takeovers:
                raise RoomError("That seat has no link to replace.")
            self.takeovers[seat] = secrets.token_urlsafe(18)
            self._touch()
            await self._send_presence()

    # ------------------------------------------------------------------- chat

    def _add_chat(self, name, text, system=False, seat=None):
        msg = {"name": name or "", "seat": seat, "text": text, "ts": int(time.time() * 1000)}
        if system:
            msg["system"] = True
        self.chat.append(msg)
        del self.chat[:-CHAT_KEEP]
        return msg

    async def _refresh(self):
        """Tell everyone about a change in who can talk."""
        if self.stage == "lobby":
            await self._send_lobby()
        else:
            await self._send_presence()

    async def bind_profile(self, player, profile_id):
        """Attach a verified profile to this person's seat (the server has already checked the secret)."""
        async with self.lock:
            if any(p is not player and p.profile == profile_id for p in self.players):
                raise RoomError("That profile is already at this table.")
            player.profile = profile_id
            self._touch()

    async def mute(self, player, seat, on):
        """Host: silence (or unsilence) one player's chat for the whole table."""
        async with self.lock:
            self._need_host(player)
            target = self._player_for(seat)
            if not isinstance(on, bool) or target is None or target is player:
                raise RoomError("Pick another player.")
            if target.muted == on:
                return
            target.muted = on
            self._touch()
            await self._refresh()

    async def set_chat(self, player, off):
        """Host: turn table chat off (or back on) for everyone."""
        async with self.lock:
            self._need_host(player)
            if not isinstance(off, bool):
                raise RoomError("Bad setting.")
            if self.chatOff == off:
                return
            self.chatOff = off
            msg = self._add_chat(None, "The host turned chat off." if off else "The host turned chat back on.", system=True)
            self._touch()
            await self._broadcast_chat(msg)
            await self._refresh()

    async def chat_say(self, player, text):
        """A line of table talk from a seated player. Everyone at the table (and any table screen) gets it."""
        async with self.lock:
            if self.chatOff:
                raise RoomError("The host turned chat off.")
            if player.muted:
                raise RoomError("The host has muted you.")
            text = clean_chat(text)
            now = time.monotonic()
            q = player.chat_times
            while q and now - q[0] > CHAT_WINDOW:
                q.popleft()
            if len(q) >= CHAT_BURST:
                raise RoomError("Slow down a little.")
            q.append(now)
            msg = self._add_chat(player.name, text, seat=player.seat)
            self._touch()
            await self._broadcast_chat(msg)

    async def emote_say(self, player, emote):
        """A one-tap reaction from a seated player, shown at their seat to everyone at the table and any table screen.
        Nothing is stored and it does not count as activity, so reactions never keep a room alive or fill the chat log."""
        async with self.lock:
            if emote not in EMOTES:
                raise RoomError("Unknown reaction.")
            if self.chatOff:
                raise RoomError("The host turned chat off.")
            if player.muted:
                raise RoomError("The host has muted you.")
            now = time.monotonic()
            q = player.emote_times
            while q and now - q[0] > EMOTE_WINDOW:
                q.popleft()
            if len(q) >= EMOTE_BURST:
                raise RoomError("Slow down a little.")
            q.append(now)
            out = {"t": "emote", "seat": player.seat, "name": player.name, "emote": emote}
            for p in list(self.players):
                if p.client:
                    await self._send(p.client, out)
            for w in list(self.watchers):
                await self._send(w, out)

    async def _broadcast_chat(self, msg, except_client=None):
        out = {"t": "chat", **msg}
        for p in list(self.players):
            if p.client and p.client is not except_client:
                await self._send(p.client, out)
        for w in list(self.watchers):
            if w is not except_client:
                await self._send(w, out)

    async def _send_chat_log(self, client):
        await self._send(client, {"t": "chatlog", "messages": list(self.chat)})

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
            self._sync_takeovers()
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

    def _need_host_or_slow_player(self, player):
        if self.mode != "slow":
            self._need_host(player)      # in slow games anyone seated can move things along: the host may be away for days

    async def next_round(self, player):
        async with self.lock:
            self._need_host_or_slow_player(player)
            if self.stage != "round_over":
                raise RoomError("The round isn't over yet.")
            await self._new_round()

    async def rematch(self, player):
        async with self.lock:
            self._need_host_or_slow_player(player)
            if self.stage != "match_over":
                raise RoomError("The match isn't over yet.")
            if self.mode == "slow":      # same seats and people: a fresh match, no lobby
                self.totals = [0] * len(self.names)
                self.wins = [0] * len(self.names)
                self.roundNo = 0
                await self._new_round()
                return
            # CPUs that were original (not a person who left) carry over; people who took a CPU's seat are players now
            self.cpus = sum(1 for s, cpu in enumerate(self.isCpu) if cpu and not self.names[s].endswith(" (CPU)"))
            self.stage = "lobby"
            self.game = None
            self.takeovers = {}
            for p in self.players:
                p.seat = None
            self.humanAt = {}
            self._touch()
            await self._send_lobby()

    async def act(self, player, action):
        async with self.lock:
            if self.stage != "round" or player.seat is None:
                raise RoomError("No round is in progress.")
            kind = action.get("type") if isinstance(action, dict) else None
            if kind in ("knock", "callout"):
                await self._table_call(player.seat, action)
                return
            try:
                self.game.apply(player.seat, action)
            except IllegalAction as e:
                raise RoomError(str(e))
            self._touch()
            await self._after_apply()
            self._wake.set()

    async def _table_call(self, seat, action):
        """Knock / call-out: allowed at any moment, so they do not use or reset the turn clock."""
        game, turn = self.game, self.game.turn
        try:
            if action["type"] == "knock":
                new = game.knock(seat)
            else:
                new = game.callout(seat, action.get("target"))
        except IllegalAction as e:
            raise RoomError(str(e))
        if not new:
            return
        self._touch()
        if game.turn != turn or game.phase == "over":
            await self._after_apply()    # a call-out can make the called seat draw at once, which moves the turn
        else:
            self._persist()
            await self._broadcast_state()
        self._wake.set()

    def _cpu_move(self, seat, forget):
        """Make the move a CPU would make in `seat`. A play that leaves 1 card is followed by a knock,
        unless this is a real CPU that rolls a lapse (`forget`)."""
        game = self.game
        try:
            action = choose_action(game.view(seat))
            game.apply(seat, action)
        except IllegalAction:
            action = {"type": "draw"}
            game.apply(seat, action)   # never stall the table on a bad CPU pick
        if action["type"] == "play" and game.phase != "over" and len(game.hands[seat]) == 1:
            if not (forget and self.rng.random() < self.cfg.cpu_forget):
                game.knock(seat)

    async def _new_round(self):
        self.game = new_game(len(self.names), self.decks, self.startEffects, self.rng)
        self.stage = "round"
        self._sync_takeovers()
        if self.roundNo == 0 or not self.matchId:
            self.matchId = secrets.token_hex(6)
        self.roundNo += 1
        self.roundPoints = None
        self.losers, self.matchWinners = [], []
        self._cursor = 0
        self.turnStart = time.time()
        self._touch()
        await self._broadcast_state()
        if self._driver is None or self._driver.done():
            self._driver = asyncio.create_task(self._drive())
        self._wake.set()

    def resume(self):
        """After a restore: get the table moving again (CPU seats, turn limits)."""
        if self.stage == "round" and (self._driver is None or self._driver.done()):
            self._driver = asyncio.create_task(self._drive())
        self._wake.set()

    async def _after_apply(self):
        if self.game.phase == "over":
            self._finish_round()
        self.turnStart = time.time()
        self._persist()
        await self._broadcast_state()

    def _finish_round(self):
        points = [scoreHand(h) for h in self.game.hands]
        for seat, pts in enumerate(points):
            self.totals[seat] += pts
        self.wins[self.game.winner] += 1
        self.roundPoints = points
        self._report_round(points)
        self.losers = [s for s, t in enumerate(self.totals) if t >= self.losingScore]
        if self.losers:
            low = min(self.totals)
            self.matchWinners = [s for s, t in enumerate(self.totals) if t == low]
            self.stage = "match_over"
            self._report_result()
        else:
            self.stage = "round_over"

    def round_record(self, points):
        """The round that just finished as plain data for the stats store. Seats held by a person with a profile carry its id."""
        winner = self.game.winner
        return {
            "code": self.code, "match": self.matchId, "round": self.roundNo, "ended": time.time(), "mode": self.mode,
            "seats": [{"seat": s, "name": self.names[s],
                       "profile": getattr(self.humanAt.get(s), "profile", None) if not self.isCpu[s] else None,
                       "cpu": bool(self.isCpu[s]), "points": points[s], "won": s == winner} for s in range(len(self.names))],
        }

    def _report_round(self, points):
        if self.on_round is None:
            return
        try:
            self.on_round(self.round_record(points))
        except Exception as e:      # recording stats must never break the game itself
            print(f"kyn: could not record round {self.roundNo} of game {self.code}: {e}", file=sys.stderr)

    def result_record(self):
        """The finished match as plain data for the history store. Seats held by a person with a profile carry its id."""
        return {
            "code": self.code, "ended": time.time(), "mode": self.mode, "rounds": self.roundNo,
            "losingScore": self.losingScore, "decks": self.decks,
            "seats": [{"seat": s, "name": self.names[s],
                       "profile": getattr(self.humanAt.get(s), "profile", None) if not self.isCpu[s] else None,
                       "cpu": bool(self.isCpu[s]), "total": self.totals[s], "wins": self.wins[s],
                       "won": s in self.matchWinners} for s in range(len(self.names))],
        }

    def _report_result(self):
        if self.on_result is None:
            return
        try:
            self.on_result(self.result_record())
        except Exception as e:      # recording history must never break the game itself
            print(f"kyn: could not record the result of game {self.code}: {e}", file=sys.stderr)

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
                if self.mode == "slow" and not self.isCpu[seat]:
                    # take-your-time game: wait for the person, however long, unless the host set a turn limit
                    self._wake.clear()
                    left = self._turn_left()
                    if left is None:
                        await self._wake.wait()
                        continue
                    try:
                        await asyncio.wait_for(self._wake.wait(), max(left, 0.0))
                        continue
                    except asyncio.TimeoutError:
                        if self.stage != "round" or game is not self.game or game.turn != seat \
                                or self.isCpu[seat] or (self._turn_left() or 0) > 0.001:
                            continue
                        # overdue: fall through and let a CPU play this one turn
                elif player is not None and not player.autopilot:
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
                if seat in game.caught:
                    await asyncio.sleep(self.cfg.callout_window)   # a chance to be called out first
                async with self.lock:
                    if self.stage != "round" or game is not self.game or game.turn != seat \
                            or self.humanAt.get(seat) is not player:     # a person took the seat over while the CPU was "thinking"
                        continue
                    self._cpu_move(seat, forget=self.isCpu[seat])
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
            "players": [{"seat": i, "name": p.name, "host": p.host, "connected": p.connected,
                         **({"muted": p.muted} if player is not None and player.host else {})}
                        for i, p in enumerate(self.players)],
            "chatOff": self.chatOff, "youMuted": bool(player is not None and player.muted),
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
        state = {
            "t": "state", "stage": self.stage, "code": self.code, "round": self.roundNo,
            "view": g.view(viewer),
            "names": list(self.names), "cpu": list(self.isCpu),
            "connected": [self.isCpu[s] is False and s in self.humanAt and self.humanAt[s].connected
                          for s in range(len(self.names))],
            "totals": list(self.totals), "wins": list(self.wins), "losingScore": self.losingScore,
            "startEffects": self.startEffects, "decks": self.decks,
            "roundPoints": self.roundPoints, "losers": list(self.losers),
            "matchWinners": list(self.matchWinners),
            "mode": self.mode, "turnLimit": self.turnLimit,
            "turnSecondsLeft": self._seconds_left(),
            "open": sorted(self.invites),
            "events": events,
            "lines": [describe_event(e, name, viewer) for e in events],
            "host": bool(viewer is not None and viewer in self.humanAt and self.humanAt[viewer].host),
            "chatOff": self.chatOff,
            "youMuted": bool(viewer is not None and viewer in self.humanAt and self.humanAt[viewer].muted),
        }
        if state["host"]:       # who is muted is the host's business, not the table's
            state["muted"] = sorted(s for s, p in self.humanAt.items() if p.muted)
        # invitation keys go to the host only, and only for seats nobody has claimed (they are single-use)
        if state["host"] and self.invites:
            state["invites"] = {str(seat): key for seat, key in self.invites.items()}
            state["shareKey"] = self.shareKey
        # takeover keys (a person replacing a CPU) go to the host only too
        if state["host"] and self.takeovers:
            state["takeovers"] = {str(seat): key for seat, key in self.takeovers.items()}
        return state

    def _seconds_left(self):
        left = self._turn_left()
        if left is None or self.stage != "round":
            return None
        return max(0, int(left))

    async def _broadcast_state(self):
        since = self._cursor
        for p in list(self.players):
            if p.client and p.seat is not None:
                await self._send(p.client, self.build_state(p.seat, since))
        for w in list(self.watchers):
            await self._send(w, self.build_state(None, since))
        self._cursor = len(self.game.events)
        self._notify_turn()

    def _notify_turn(self):
        """Slow games: when the turn passes to a person who is away and has a phone registered, nudge them (at most once a minute)."""
        if self.notify is None or self.mode != "slow" or self.game is None:
            return
        if self.stage != "round":
            self._turn_seen = None
            return
        turn = self.game.turn
        if turn == self._turn_seen:
            return
        self._turn_seen = turn
        who = self.humanAt.get(turn)
        if who is None or who.connected or who.autopilot or not who.devices:
            return
        now = time.monotonic()
        if now - who.last_push < self.cfg.push_cooldown:
            return
        who.last_push = now
        asyncio.get_running_loop().create_task(self._send_turn_push(who))

    async def _send_turn_push(self, who):
        try:
            await self.notify(self, who)
        except Exception as e:      # a notification must never hurt the game
            print(f"kyn: could not notify a player in game {self.code}: {type(e).__name__}", file=sys.stderr)

    async def add_device(self, player, device):
        """Register a phone for this seat. Re-registering is harmless; at most MAX_DEVICES are kept (the oldest is dropped)."""
        async with self.lock:
            if device in player.devices:
                player.devices.remove(device)
            player.devices.append(device)
            del player.devices[:-MAX_DEVICES]
            self._persist()

    async def drop_device(self, player, device):
        async with self.lock:
            if device in player.devices:
                player.devices.remove(device)
                self._persist()

    async def _send_presence(self, except_client=None):
        """Someone connected/disconnected/was replaced: refresh everyone's state with no new events."""
        since = len(self.game.events) if self.game else 0
        for p in list(self.players):
            if p.client and p.client is not except_client and p.seat is not None:
                await self._send(p.client, self.build_state(p.seat, since))
        for w in list(self.watchers):
            await self._send(w, self.build_state(None, since))

    # ------------------------------------------------------------- saving

    def to_dict(self):
        """A slow game as plain data (see store.py). Contains every hand and token: keep it private."""
        return {
            "version": 1, "code": self.code, "mode": self.mode, "stage": self.stage,
            "cpus": self.cpus, "startEffects": self.startEffects, "losingScore": self.losingScore,
            "decks": self.decks, "turnLimit": self.turnLimit,
            "names": self.names, "isCpu": self.isCpu, "totals": self.totals, "wins": self.wins,
            "roundNo": self.roundNo, "roundPoints": self.roundPoints, "matchId": self.matchId,
            "losers": self.losers, "matchWinners": self.matchWinners,
            "players": [{"name": p.name, "token": p.token, "host": p.host, "seat": p.seat, "muted": p.muted,
                         "profile": p.profile, "devices": p.devices}
                        for p in self.players],
            "chatOff": self.chatOff,
            "invites": {str(k): v for k, v in self.invites.items()},
            "shareKey": self.shareKey,
            "takeovers": {str(k): v for k, v in self.takeovers.items()},
            "chat": self.chat,
            "touched": self.touched_wall,
            "game": self.game.to_dict() if self.game is not None else None,
        }

    @classmethod
    def from_dict(cls, data, cfg, store=None, on_empty=None, on_result=None, notify=None, on_round=None):
        """Rebuild a saved slow game. Raises ValueError/KeyError/TypeError if the data is damaged."""
        if data.get("version") != 1 or data["mode"] != "slow" or data["game"] is None:
            raise ValueError("unsupported saved game")
        room = cls(data["code"], cfg, on_empty=on_empty, mode="slow", store=store, on_result=on_result, notify=notify, on_round=on_round)
        room.stage = data["stage"]
        if room.stage not in ("round", "round_over", "match_over"):
            raise ValueError("bad stage")
        room.cpus, room.startEffects, room.losingScore = data["cpus"], data["startEffects"], data["losingScore"]
        room.decks, room.turnLimit = data["decks"], data["turnLimit"]
        check_decks(room.decks), check_losing_score(room.losingScore), check_turn_limit(room.turnLimit)
        room.names, room.isCpu = list(data["names"]), list(data["isCpu"])
        room.totals, room.wins = list(data["totals"]), list(data["wins"])
        room.roundNo, room.roundPoints = data["roundNo"], data["roundPoints"]
        room.matchId = data.get("matchId") or secrets.token_hex(6)      # saves from before round stats have none
        room.losers, room.matchWinners = list(data["losers"]), list(data["matchWinners"])
        room.game = Game.from_dict(data["game"])
        n = room.game.seatCount
        if not (len(room.names) == len(room.isCpu) == len(room.totals) == len(room.wins) == n):
            raise ValueError("seat counts disagree")
        for entry in data["players"]:
            p = Player(clean_name(entry["name"]))
            p.token, p.host, p.seat = entry["token"], bool(entry["host"]), entry["seat"]
            p.muted = bool(entry.get("muted", False))
            p.profile = entry.get("profile") if isinstance(entry.get("profile"), str) else None
            devs = entry.get("devices")
            p.devices = [d for d in devs if isinstance(d, str)][-MAX_DEVICES:] if isinstance(devs, list) else []
            if not isinstance(p.token, str) or not isinstance(p.seat, int) or not 0 <= p.seat < n:
                raise ValueError("bad player")
            room.players.append(p)
            room.humanAt[p.seat] = p
        room.invites = {int(k): v for k, v in data["invites"].items()}
        if any(not 0 <= k < n or not isinstance(v, str) for k, v in room.invites.items()):
            raise ValueError("bad invites")
        room.shareKey = data.get("shareKey")
        if room.shareKey is not None and not isinstance(room.shareKey, str):
            raise ValueError("bad invites")
        room._sync_share()
        room.chatOff = bool(data.get("chatOff", False))
        room.takeovers = {int(k): v for k, v in data.get("takeovers", {}).items()}
        room._sync_takeovers()      # also covers files saved before takeover links existed
        for entry in data.get("chat", []):
            if isinstance(entry, dict) and isinstance(entry.get("text"), str) and isinstance(entry.get("name"), str):
                room.chat.append({"name": entry["name"][:NAME_MAX], "seat": entry.get("seat") if isinstance(entry.get("seat"), int) else None,
                                  "text": entry["text"][:CHAT_MAX], "ts": int(entry.get("ts") or 0),
                                  **({"system": True} if entry.get("system") else {})})
        del room.chat[:-CHAT_KEEP]
        room._cursor = len(room.game.events)
        room.touched_wall = float(data["touched"])
        room.turnStart = time.time()      # downtime must not count against anyone's turn
        return room

    # ------------------------------------------------------------- housekeeping

    async def tick(self, now):
        """Called every few seconds. Returns True if the room should be removed."""
        async with self.lock:
            if self.mode == "slow":
                # games meant to be played over days are never closed for being empty, only for going stale
                return time.time() - self.touched_wall > self.cfg.slow_idle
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

    async def close(self, reason, keep=False):
        """keep=True (server shutdown) closes the connections but leaves a slow game's saved file in place."""
        async with self.lock:
            await self._close(reason, keep)

    async def _close(self, reason, keep=False):
        if self.closed:
            return
        self.closed = True
        if self.mode == "slow" and self.store is not None and not keep:
            self.store.delete(self.code)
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
