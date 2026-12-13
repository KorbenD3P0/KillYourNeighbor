"""Kill Your Neighbor online server: one WebSocket endpoint (/ws) plus /health.

Run:  python3 server.py            (listens on 127.0.0.1:8791; put the Cloudflare tunnel in front)
Env:  KYN_PORT, KYN_HOST, KYN_ALLOWED_ORIGINS (comma list), KYN_DEV=1 (skip the Origin check),
      KYN_DATA_DIR (where "take your time" games are saved; default: a data/ folder next to this file)
"""
import asyncio
import collections
import json
import os
import sys
import time

from aiohttp import WSCloseCode, WSMsgType, web

from rooms import (MAX_PLAYERS, Config, check_decks, check_losing_score, check_seats, check_turn_limit, Room, RoomError,
                   normalize_code, random_code, validate_custom_code, NOT_OPEN, BAD_INVITE)
from circles import Circles
from handoff import Handoffs, TTL as HANDOFF_TTL
import webpush
from push import INVALID, sender_from_env
from profiles import Profiles, ProfileError
from store import Store

DEFAULT_ORIGINS = "https://dienamic-engine.com,https://www.dienamic-engine.com,https://play.dienamic-engine.com"
MAX_MSG_BYTES = 4096
LOOPBACK = {"127.0.0.1", "::1"}


class Limiter:
    """Sliding window: at most `limit` events per `window` seconds for each key."""

    def __init__(self, limit, window):
        self.limit, self.window = limit, window
        self.hits = collections.defaultdict(collections.deque)

    def _trim(self, key, now):
        q = self.hits[key]
        while q and now - q[0] > self.window:
            q.popleft()
        if not q:
            self.hits.pop(key, None)
            return None
        return q

    def blocked(self, key):
        q = self._trim(key, time.monotonic())
        return q is not None and len(q) >= self.limit

    def hit(self, key):
        now = time.monotonic()
        self._trim(key, now)
        self.hits[key].append(now)


class WsClient:
    def __init__(self, ws, ip, msg_limit=40):
        self.ws, self.ip, self.msg_limit = ws, ip, msg_limit
        self.room = None
        self.player = None
        self.watching = False
        self._times = collections.deque()

    async def send(self, msg):
        await self.ws.send_str(json.dumps(msg, separators=(",", ":")))

    async def close(self):
        await self.ws.close()

    def allow_message(self):
        """Per-connection flood guard: msg_limit messages per 10 seconds."""
        now = time.monotonic()
        while self._times and now - self._times[0] > 10:
            self._times.popleft()
        self._times.append(now)
        return len(self._times) <= self.msg_limit


def client_ip(request):
    # cloudflared connects from loopback and passes the visitor's address in a header;
    # a header from anywhere else is not trusted.
    if request.remote in LOOPBACK:
        fwd = request.headers.get("CF-Connecting-IP") or request.headers.get("X-Forwarded-For", "")
        if fwd:
            return fwd.split(",")[0].strip()
    return request.remote or "unknown"


def make_app(cfg=None, allowed_origins=None, dev=False, data_dir=None, pusher=None, webpusher=None):
    """data_dir: where take-your-time games are saved and reloaded. None keeps them in memory only (tests)."""
    cfg = cfg or Config()
    app = web.Application()
    app["cfg"] = cfg
    app["rooms"] = {}
    app["pusher"] = pusher if pusher is not None else sender_from_env(os.environ, data_dir)    # phone notifications; off without a service account
    app["webpusher"] = webpusher if webpusher is not None else webpush.sender_from_env(os.environ, data_dir)   # browser notifications; key kept in the data folder
    app["store"], app["store_error"] = None, None
    if data_dir:
        try:
            app["store"] = Store(data_dir)
        except OSError as e:     # live games must still work if the save folder is unusable
            app["store_error"] = str(e)
            print(f"kyn: take-your-time games are disabled, cannot use {data_dir!r}: {e}", file=sys.stderr)
    app["profiles"], app["profiles_error"] = None, None
    try:
        if app["store"]:
            db_path = os.path.join(app["store"].path, "profiles.db")
        elif data_dir:
            raise OSError("the data folder is unusable")      # never keep profiles only in memory when they were meant to be saved
        else:
            db_path = ":memory:"                               # tests
        app["profiles"] = Profiles(db_path)
        app["circles"] = Circles(app["profiles"])
        if db_path != ":memory:":
            os.chmod(db_path, 0o600)
    except Exception as e:     # live games must still work if the profile database is unusable
        app["profiles_error"] = str(e)
        print(f"kyn: profiles are disabled, cannot open the profile database: {e}", file=sys.stderr)
    app["dev"] = dev
    origins = allowed_origins if allowed_origins is not None else \
        [o.strip() for o in os.environ.get("KYN_ALLOWED_ORIGINS", DEFAULT_ORIGINS).split(",") if o.strip()]
    app["origins"] = set(origins)
    app["join_fail"] = Limiter(10, 60)       # wrong-code guesses per IP per minute
    app["create"] = Limiter(8, 600)          # rooms created per IP per 10 minutes
    app["new_profile"] = Limiter(10, 3600)   # profiles made per IP per hour
    app["profile_fail"] = Limiter(10, 60)    # wrong profile secrets per IP per minute
    app["circle_fail"] = Limiter(10, 60)     # wrong circle codes per IP per minute
    app["push_reg"] = Limiter(30, 60)        # device registrations per IP per minute
    app["handoffs"] = Handoffs()             # transfer codes, in memory only
    app["handoff_new"] = Limiter(10, 600)    # transfer codes issued per IP per 10 minutes
    app["handoff_fail"] = Limiter(10, 60)    # wrong transfer codes per IP per minute
    app["conns"] = collections.Counter()
    app["sockets"] = set()                   # every open WebSocket, so a shutdown can hang up on all of them at once
    app.router.add_get("/ws", ws_handler)
    app.router.add_get("/health", health)
    app.on_shutdown.append(_hang_up)
    app.on_startup.append(_load_saved)
    app.on_startup.append(lambda a: _start_janitor(a))
    app.on_cleanup.append(lambda a: _stop_janitor(a))
    return app


async def health(request):
    return web.json_response({"ok": True, "rooms": len(request.app["rooms"])})


async def _janitor(app):
    while True:
        await asyncio.sleep(5)
        now = time.monotonic()
        for room in list(app["rooms"].values()):
            if await room.tick(now):
                await room.close("This game timed out.")


async def _load_saved(app):
    """Bring back take-your-time games saved before the last stop. A bad file is skipped, never fatal."""
    store, rooms = app["store"], app["rooms"]
    if store is None:
        return
    for data in store.load_all():
        try:
            room = Room.from_dict(data, app["cfg"], store=store, on_empty=lambda r: rooms.pop(r.code, None),
                                  on_result=_result_recorder(app), on_round=_round_recorder(app), notify=_turn_notifier(app))
        except (ValueError, KeyError, TypeError, AttributeError) as e:
            print(f"kyn: could not restore saved game {data.get('code')!r}: {e}", file=sys.stderr)
            continue
        rooms[room.code] = room
        room.resume()


async def _start_janitor(app):
    app["janitor"] = asyncio.create_task(_janitor(app))


async def _hang_up(app):
    """Runs the moment the server is told to stop. Players' sockets never end by themselves, and the server would wait
    for them (aiohttp's shutdown timeout) while systemd gives up and kills it. Close them with "going away", the code that
    means "reconnect later": clients keep their seat and come back when the server is up again. (Deliberately NOT the
    "closed" message: that tells a client its game is over, and it forgets the seat.)"""
    sockets = list(app["sockets"])
    await asyncio.gather(*(ws.close(code=WSCloseCode.GOING_AWAY, message=b"Server restarting") for ws in sockets),
                         return_exceptions=True)


async def _stop_janitor(app):
    app["janitor"].cancel()
    if app["profiles"] is not None:
        app["profiles"].close()
    for room in list(app["rooms"].values()):
        await room.close("Server restarting.", keep=True)


async def ws_handler(request):
    app = request.app
    origin = request.headers.get("Origin")
    if not app["dev"] and origin not in app["origins"]:
        return web.Response(status=403, text="Forbidden")
    ip = client_ip(request)
    if app["conns"][ip] >= 10:
        return web.Response(status=429, text="Too many connections")

    ws = web.WebSocketResponse(max_msg_size=MAX_MSG_BYTES, heartbeat=25)
    await ws.prepare(request)
    app["conns"][ip] += 1
    client = WsClient(ws, ip, app["cfg"].msg_limit)
    app["sockets"].add(ws)
    try:
        async for msg in ws:
            if msg.type != WSMsgType.TEXT:
                continue
            if not client.allow_message():
                await client.send({"t": "error", "msg": "Slow down."})
                await ws.close()
                break
            try:
                data = json.loads(msg.data)
                if not isinstance(data, dict) or not isinstance(data.get("t"), str):
                    raise RoomError("Bad message.")
                await dispatch(app, client, data)
            except RoomError as e:
                await client.send({"t": "error", "msg": str(e)})
            except (ValueError, TypeError):
                await client.send({"t": "error", "msg": "Bad message."})
    finally:
        app["sockets"].discard(ws)
        app["conns"][ip] -= 1
        if app["conns"][ip] <= 0:
            del app["conns"][ip]
        if client.room is not None:
            await client.room.disconnect(client)
    return ws


def _guard_guess(app, client):
    if app["join_fail"].blocked(client.ip):
        raise RoomError("Too many tries. Wait a minute and try again.")


def _find_room(app, client, raw_code):
    """Look up a room for a joiner. A miss counts against the caller's guess budget."""
    _guard_guess(app, client)
    room = app["rooms"].get(normalize_code(raw_code))
    if room is None:
        app["join_fail"].hit(client.ip)
        raise RoomError(NOT_OPEN)
    return room


MAX_LOOKUPS = 20


def _result_recorder(app):
    """What a room calls when a match ends: keep it in the history of any profiles that played."""
    def record(rec):
        if app["profiles"] is not None:
            app["profiles"].record(rec)
    return record


def _round_recorder(app):
    """What a room calls when a round ends: add it to the stats of any profiles that played."""
    def record(rec):
        if app["profiles"] is not None:
            app["profiles"].record_round(rec)
    return record


def _profiles(app):
    if app["profiles"] is None:
        raise RoomError("Profiles are unavailable right now.")
    return app["profiles"]


def _own_profile(app, client, data):
    """The profile named by data's id and secret, or an error. Wrong secrets count against a per-IP guess budget."""
    if app["profile_fail"].blocked(client.ip):
        raise RoomError("Too many tries. Wait a minute and try again.")
    profiles = _profiles(app)
    try:
        profiles.require(data.get("id"), data.get("secret"))
    except ProfileError as e:
        app["profile_fail"].hit(client.ip)
        raise RoomError(str(e))
    return profiles


def _profile_view(profiles, pid, limit=20, before=None):
    name = profiles.db.execute("SELECT name FROM profiles WHERE id = ?", (pid,)).fetchone()[0]
    try:
        limit = int(limit)
        before = None if before is None else int(before)
    except (TypeError, ValueError):
        raise RoomError("Bad message.")
    return {"t": "profile", "id": pid, "name": name, "stats": profiles.stats(pid),
            "achievements": profiles.achievements(pid), "history": profiles.history(pid, limit, before)}


async def _profile_message(app, client, t, data):
    """profile_new / profile_get / profile_rename / profile_delete: work in or out of a room."""
    try:
        if t == "profile_new":
            if app["new_profile"].blocked(client.ip):
                raise RoomError("You've made a lot of profiles. Try again later.")
            made = _profiles(app).create(data.get("name"))
            app["new_profile"].hit(client.ip)
            await client.send({**_profile_view(app["profiles"], made["id"]), "secret": made["secret"]})
        elif t == "profile_get":
            profiles = _own_profile(app, client, data)
            await client.send(_profile_view(profiles, data["id"], data.get("limit", 20), data.get("before")))
        elif t == "profile_rename":
            profiles = _own_profile(app, client, data)
            profiles.rename(data["id"], data["secret"], data.get("name"))
            await client.send(_profile_view(profiles, data["id"]))
        else:
            profiles = _own_profile(app, client, data)
            profiles.delete(data["id"], data["secret"])
            await client.send({"t": "profile_deleted"})
    except ProfileError as e:
        raise RoomError(str(e))


CIRCLE_MESSAGES = ("circle_list", "circle_new", "circle_join", "circle_get", "circle_leave", "circle_remove", "circle_rename")


async def _circle_message(app, client, t, data):
    """Circles: every message proves the profile first, so only members see a circle's names and numbers."""
    profiles = _own_profile(app, client, data)
    circles = app["circles"]
    pid = data["id"]

    def circle_id():
        cid = data.get("circle")
        if isinstance(cid, bool) or not isinstance(cid, int):
            raise RoomError("Bad message.")
        return cid
    try:
        if t == "circle_list":
            await client.send({"t": "circles", "circles": circles.mine(pid)})
        elif t == "circle_new":
            await client.send({"t": "circle", **circles.board(pid, circles.create(pid, data.get("name")))})
        elif t == "circle_join":
            if app["circle_fail"].blocked(client.ip):
                raise RoomError("Too many tries. Wait a minute and try again.")
            try:
                cid = circles.join(pid, data.get("code"))
            except ProfileError:
                app["circle_fail"].hit(client.ip)
                raise
            await client.send({"t": "circle", **circles.board(pid, cid)})
        elif t == "circle_get":
            await client.send({"t": "circle", **circles.board(pid, circle_id())})
        elif t == "circle_leave":
            circles.leave(pid, circle_id())
            await client.send({"t": "circles", "circles": circles.mine(pid)})
        elif t == "circle_remove":
            member = data.get("member")
            if not isinstance(member, str):
                raise RoomError("Bad message.")
            circles.remove(pid, circle_id(), member)
            await client.send({"t": "circle", **circles.board(pid, circle_id())})
        else:
            circles.rename(pid, circle_id(), data.get("name"))
            await client.send({"t": "circle", **circles.board(pid, circle_id())})
    except ProfileError as e:
        raise RoomError(str(e))


def _turn_notifier(app):
    """What a room calls when it is an away player's turn: one short message to each phone registered for the seat."""
    async def notify(room, player):
        for device in list(player.devices):
            sender = app["webpusher"] if webpush.is_web_device(device) else app["pusher"]      # a browser or a phone app
            if not sender.enabled:
                continue
            if await sender.send(device, "Kill Your Neighbor", f"It's your turn in game {room.code}.",
                                 {"type": "turn", "code": room.code}) == INVALID:
                await room.drop_device(player, device)       # the app was uninstalled, the token rotated or the browser unsubscribed
    return notify


async def _push_message(app, client, t, data):
    """push_status / push_register / push_unregister. A phone proves it holds a seat with the seat's own token."""
    if t == "push_status":
        on = bool(app["webpusher"].enabled)
        await client.send({"t": "push_status", "enabled": bool(app["pusher"].enabled), "web": on,
                           "vapidKey": app["webpusher"].public_key if on else None})
        return
    if app["push_reg"].blocked(client.ip):
        raise RoomError("Slow down a little.")
    app["push_reg"].hit(client.ip)
    device = data.get("device")
    is_web = webpush.is_web_device(device)
    if not (app["webpusher"] if is_web else app["pusher"]).enabled:
        raise RoomError("Notifications aren't available right now.")
    if not isinstance(device, str) or not 20 <= len(device) <= (webpush.MAX_DEVICE_CHARS if is_web else 1024) or any(ch.isspace() for ch in device):
        raise RoomError("Bad message.")
    if is_web and t == "push_register" and webpush.parse_device(device) is None:
        raise RoomError("That browser can't be notified.")           # not one of the browser makers' push services, or damaged
    if app["join_fail"].blocked(client.ip):
        raise RoomError("Too many tries. Wait a minute and try again.")
    room = app["rooms"].get(normalize_code(data.get("code")))
    player = room.player_by_token(data.get("token")) if room is not None else None
    if player is None or room.mode != "slow":
        app["join_fail"].hit(client.ip)
        raise RoomError("That game is no longer available.")
    if t == "push_register":
        await room.add_device(player, device)
        await client.send({"t": "push_registered", "code": room.code})
    else:
        await room.drop_device(player, device)
        await client.send({"t": "push_unregistered", "code": room.code})


async def _handoff_message(app, client, t, data):
    """handoff_new: bundle a profile and/or seats under a one-time code. handoff_claim: redeem a code on the new device."""
    if t == "handoff_claim":
        if app["handoff_fail"].blocked(client.ip):
            raise RoomError("Too many tries. Wait a minute and try again.")
        got = app["handoffs"].claim(data.get("code"))
        if got is None:
            app["handoff_fail"].hit(client.ip)
            raise RoomError("That transfer code is wrong, already used, or has expired. Make a new one on the other device.")
        await client.send({"t": "handoff_data", **got})
        return
    if app["handoff_new"].blocked(client.ip):
        raise RoomError("You've made a lot of transfer codes. Try again in a few minutes.")
    payload = {"profile": None, "games": []}
    if data.get("id") is not None or data.get("secret") is not None:
        profiles = _own_profile(app, client, data)
        payload["profile"] = {"id": data["id"], "secret": data["secret"],
                              "name": profiles.check(data["id"], data["secret"])}
    entries = data.get("games", [])
    if not isinstance(entries, list) or len(entries) > MAX_LOOKUPS:
        raise RoomError("Bad message.")
    for e in entries:
        if not isinstance(e, dict) or not isinstance(e.get("code"), str):
            raise RoomError("Bad message.")
        code = normalize_code(e["code"])
        room = app["rooms"].get(code)
        player = room.player_by_token(e.get("token")) if room is not None else None
        if player is not None:                          # only seats that are really held and still running travel
            payload["games"].append({"code": code, "token": e["token"], "name": player.name})
    if payload["profile"] is None and not payload["games"]:
        raise RoomError("There is nothing to transfer. Sign in to a profile or join a game first.")
    code = app["handoffs"].create(payload)
    if code is None:
        raise RoomError("Transfers are busy right now. Try again in a few minutes.")
    app["handoff_new"].hit(client.ip)
    await client.send({"t": "handoff", "code": code, "expires": HANDOFF_TTL,
                       "profile": bool(payload["profile"]), "games": len(payload["games"])})


def _game_summaries(app, entries):
    """The "My games" list: for each saved {code, token} that still holds a seat, a summary of that game.
    Games that ended, or tokens that no longer match, are reported as gone. Tokens are never echoed back."""
    if not isinstance(entries, list) or len(entries) > MAX_LOOKUPS:
        raise RoomError("Bad message.")
    out = []
    for e in entries:
        if not isinstance(e, dict) or not isinstance(e.get("code"), str):
            raise RoomError("Bad message.")
        code = normalize_code(e["code"])
        room = app["rooms"].get(code)
        player = room.player_by_token(e.get("token")) if room is not None else None
        out.append(room.summary(player) if player is not None else {"code": code, "gone": True})
    return out


async def dispatch(app, client, data):
    t = data["t"]
    if t == "ping":
        await client.send({"t": "pong"})
        return
    if t == "games":
        await client.send({"t": "games", "games": _game_summaries(app, data.get("games"))})
        return
    if t in ("profile_new", "profile_get", "profile_rename", "profile_delete"):
        await _profile_message(app, client, t, data)
        return
    if t in ("push_status", "push_register", "push_unregister"):
        await _push_message(app, client, t, data)
        return
    if t in ("handoff_new", "handoff_claim"):
        await _handoff_message(app, client, t, data)
        return
    if t in CIRCLE_MESSAGES:
        await _circle_message(app, client, t, data)
        return

    if client.room is None:
        if t == "create":
            await _create(app, client, data)
        elif t == "join":
            room = _find_room(app, client, data.get("code"))
            try:
                await room.join(data.get("name"), client)
            except RoomError as e:
                if str(e) == NOT_OPEN:
                    app["join_fail"].hit(client.ip)
                raise
        elif t == "claim":
            room = _find_room(app, client, data.get("code"))
            try:
                await room.claim(data.get("key"), data.get("name"), client)
            except RoomError as e:
                if str(e) == BAD_INVITE:
                    app["join_fail"].hit(client.ip)
                raise
        elif t == "rejoin":
            room = _find_room(app, client, data.get("code"))
            try:
                await room.rejoin(data.get("token"), client)
            except RoomError:
                app["join_fail"].hit(client.ip)
                raise
        elif t == "watch":
            room = _find_room(app, client, data.get("code"))
            await room.watch(client)
        else:
            raise RoomError("Create or join a game first.")
        return

    room, player = client.room, client.player
    if client.watching:
        raise RoomError("This screen is watch-only.")
    if t == "act":
        await room.act(player, data.get("action"))
    elif t == "config":
        await room.configure(player, data.get("cpus"), data.get("startEffects"), data.get("losingScore"),
                             data.get("decks"))
    elif t == "start":
        await room.start(player)
    elif t == "kick":
        await room.kick(player, data.get("seat"))
    elif t == "skip":
        await room.play_for(player)
    elif t == "reissue":
        await room.reissue(player, data.get("seat"))
    elif t == "next":
        await room.next_round(player)
    elif t == "rematch":
        await room.rematch(player)
    elif t == "chat":
        await room.chat_say(player, data.get("text"))
    elif t == "emote":
        await room.emote_say(player, data.get("emote"))
    elif t == "mute":
        await room.mute(player, data.get("seat"), data.get("on", True))
    elif t == "chatoff":
        await room.set_chat(player, data.get("off", True))
    elif t == "renew":
        await room.renew(player, data.get("seat"))
    elif t == "bind":
        profiles = _own_profile(app, client, data)
        await room.bind_profile(player, data["id"])
        await client.send({"t": "bound", "id": data["id"], "name": profiles.check(data["id"], data["secret"])})
    elif t == "leave":
        await room.leave(player)
    else:
        raise RoomError("Unknown message.")


async def _create(app, client, data):
    if app["create"].blocked(client.ip):
        raise RoomError("You've created a lot of games. Try again in a few minutes.")
    rooms = app["rooms"]
    if len(rooms) >= app["cfg"].max_rooms:
        raise RoomError("The server is busy. Try again in a few minutes.")
    raw = data.get("code")
    if raw is None or raw == "":
        code = random_code(rooms)
    else:
        code = normalize_code(raw)
        validate_custom_code(code)
        if code in rooms:
            raise RoomError("That code is already in use. Pick another.")
    cpus = data.get("cpus")
    if cpus is not None and (not isinstance(cpus, int) or isinstance(cpus, bool) or not 0 <= cpus < MAX_PLAYERS):
        raise RoomError(f"CPU count must be 0 to {MAX_PLAYERS - 1}.")
    effects = data.get("startEffects")
    if effects is not None and not isinstance(effects, bool):
        raise RoomError("Bad setting.")
    losing = data.get("losingScore")
    if losing is not None:
        check_losing_score(losing)
    decks = data.get("decks")
    if decks is not None:
        check_decks(decks)
    mode = data.get("mode", "live")
    if mode not in ("live", "slow"):
        raise RoomError("Bad setting.")
    if mode == "slow" and app["store_error"]:
        raise RoomError("Take-your-time games are unavailable right now. Start a live game, or try again later.")
    seats, turn_limit = data.get("seats"), data.get("turnLimit", 0)
    if mode == "slow":
        check_seats(1 if seats is None else seats, cpus or 0)
        check_turn_limit(turn_limit)
    app["create"].hit(client.ip)
    room = Room(code, app["cfg"], on_empty=lambda r: rooms.pop(r.code, None), mode=mode,
                store=app["store"] if mode == "slow" else None, on_result=_result_recorder(app),
                on_round=_round_recorder(app), notify=_turn_notifier(app))
    rooms[code] = room
    try:
        if mode == "slow":
            await room.create_slow(data.get("name"), client, 1 if seats is None else seats, cpus or 0,
                                   True if effects is None else effects, 300 if losing is None else losing,
                                   1 if decks is None else decks, turn_limit)
            return
        player = await room.join(data.get("name"), client)
        if cpus is not None or effects is not None or losing is not None or decks is not None:
            await room.configure(player, cpus, effects, losing, decks)
    except RoomError:
        rooms.pop(code, None)
        await room.close("Could not create the game.")
        raise


def main():
    data_dir = os.environ.get("KYN_DATA_DIR") or os.path.join(os.path.dirname(os.path.abspath(__file__)), "data")
    app = make_app(dev=os.environ.get("KYN_DEV") == "1", data_dir=data_dir)
    web.run_app(app, host=os.environ.get("KYN_HOST", "127.0.0.1"),
                port=int(os.environ.get("KYN_PORT", "8791")),
                shutdown_timeout=5)       # sockets are hung up on first (see _hang_up); this only bounds any stragglers


if __name__ == "__main__":
    main()
