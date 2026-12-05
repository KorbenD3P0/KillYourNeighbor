"""Kill Your Neighbor online server: one WebSocket endpoint (/ws) plus /health.

Run:  python3 server.py            (listens on 127.0.0.1:8791; put the Cloudflare tunnel in front)
Env:  KYN_PORT, KYN_HOST, KYN_ALLOWED_ORIGINS (comma list), KYN_DEV=1 (skip the Origin check)
"""
import asyncio
import collections
import json
import os
import time

from aiohttp import WSMsgType, web

from rooms import (MAX_PLAYERS, Config, check_decks, check_losing_score, Room, RoomError, normalize_code, random_code, validate_custom_code, NOT_OPEN)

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


def make_app(cfg=None, allowed_origins=None, dev=False):
    cfg = cfg or Config()
    app = web.Application()
    app["cfg"] = cfg
    app["rooms"] = {}
    app["dev"] = dev
    origins = allowed_origins if allowed_origins is not None else \
        [o.strip() for o in os.environ.get("KYN_ALLOWED_ORIGINS", DEFAULT_ORIGINS).split(",") if o.strip()]
    app["origins"] = set(origins)
    app["join_fail"] = Limiter(10, 60)       # wrong-code guesses per IP per minute
    app["create"] = Limiter(8, 600)          # rooms created per IP per 10 minutes
    app["conns"] = collections.Counter()
    app.router.add_get("/ws", ws_handler)
    app.router.add_get("/health", health)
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


async def _start_janitor(app):
    app["janitor"] = asyncio.create_task(_janitor(app))


async def _stop_janitor(app):
    app["janitor"].cancel()
    for room in list(app["rooms"].values()):
        await room.close("Server restarting.")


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


async def dispatch(app, client, data):
    t = data["t"]
    if t == "ping":
        await client.send({"t": "pong"})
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
    elif t == "next":
        await room.next_round(player)
    elif t == "rematch":
        await room.rematch(player)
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
    app["create"].hit(client.ip)
    room = Room(code, app["cfg"], on_empty=lambda r: rooms.pop(r.code, None))
    rooms[code] = room
    try:
        player = await room.join(data.get("name"), client)
        if cpus is not None or effects is not None or losing is not None or decks is not None:
            await room.configure(player, cpus, effects, losing, decks)
    except RoomError:
        rooms.pop(code, None)
        await room.close("Could not create the game.")
        raise


def main():
    app = make_app(dev=os.environ.get("KYN_DEV") == "1")
    web.run_app(app, host=os.environ.get("KYN_HOST", "127.0.0.1"),
                port=int(os.environ.get("KYN_PORT", "8791")))


if __name__ == "__main__":
    main()
