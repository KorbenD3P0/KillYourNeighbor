import asyncio
import dataclasses
import json
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

import aiohttp
from aiohttp import WSMsgType
from aiohttp.test_utils import TestClient, TestServer

from rooms import Config, MAX_PLAYERS
from server import make_app
from cpu import choose_action


class Bot:
    """A fake phone: a real WebSocket plus a record of everything the server sent it."""

    def __init__(self, ws):
        self.ws = ws
        self.raw = []
        self.q = asyncio.Queue()
        self.last = {}
        self.task = asyncio.create_task(self._pump())

    async def _pump(self):
        async for m in self.ws:
            if m.type == WSMsgType.TEXT:
                self.raw.append(m.data)
                d = json.loads(m.data)
                self.last[d["t"]] = d
                self.q.put_nowait(d)
        self.q.put_nowait({"t": "__closed__"})

    async def send(self, **kw):
        await self.ws.send_str(json.dumps(kw))

    async def recv(self, *types, timeout=5):
        while True:
            m = await asyncio.wait_for(self.q.get(), timeout)
            if m["t"] in types:
                return m
            if m["t"] == "__closed__":
                raise AssertionError(f"socket closed while waiting for {types}")

    async def closed(self, timeout=5):
        return (await self.recv("__closed__", timeout=timeout))["t"] == "__closed__"


async def autoplay(bot, timeout=20):
    """Play like a human would, using only this seat's own view, until the round ends."""
    m = bot.last.get("state") or await bot.recv("state", timeout=timeout)   # the state it already holds
    while True:
        if m["stage"] in ("round_over", "match_over"):
            return m
        v = m["view"]
        if m["stage"] == "round" and v["turn"] == v["seat"] and v["phase"] in ("play", "choose_suit"):
            await bot.send(t="act", action=choose_action(v))
        m = await bot.recv("state", timeout=timeout)


class Base(unittest.IsolatedAsyncioTestCase):
    cfg = Config(cpu_delay=0, cpu_forget=0, callout_window=0, grace=0.3, msg_limit=100000)   # bots play far faster than people
    dev = True

    async def asyncSetUp(self):
        self.app = make_app(dataclasses.replace(self.cfg), dev=self.dev, allowed_origins=["https://good.example"])
        self.client = TestClient(TestServer(self.app))
        await self.client.start_server()
        self.bots = []

    async def asyncTearDown(self):
        await self.client.close()

    async def bot(self, headers=None):
        b = Bot(await self.client.ws_connect("/ws", headers=headers))
        self.bots.append(b)
        return b

    async def host(self, name="Host", **kw):
        b = await self.bot()
        await b.send(t="create", name=name, **kw)
        hello = await b.recv("hello", "error")
        self.assertEqual(hello["t"], "hello", hello)
        return b, hello

    async def guest(self, code, name):
        b = await self.bot()
        await b.send(t="join", code=code, name=name)
        hello = await b.recv("hello", "error")
        self.assertEqual(hello["t"], "hello", hello)
        return b, hello


class Lobby(Base):
    async def test_create_gives_random_code_and_host(self):
        b, hello = await self.host()
        self.assertTrue(hello["host"])
        self.assertEqual(hello["seat"], None)
        self.assertEqual(len(hello["code"]), 4)
        self.assertTrue(set(hello["code"]) <= set("ABCDEFGHJKLMNPQRSTUVWXYZ"))

    async def test_same_code_same_game_case_and_space_insensitive(self):
        a, h = await self.host()
        b, hb = await self.guest(" " + h["code"].lower() + " ", "Bea")
        self.assertEqual(hb["code"], h["code"])
        self.assertFalse(hb["host"])
        lob = await a.recv("lobby")
        while len(lob["players"]) < 2:
            lob = await a.recv("lobby")
        self.assertEqual([p["name"] for p in lob["players"]], ["Host", "Bea"])

    async def test_joining_an_unknown_code_never_creates_a_room(self):
        b = await self.bot()
        await b.send(t="join", code="QQQQ", name="Zed")
        self.assertEqual((await b.recv("error"))["t"], "error")
        self.assertEqual(len(self.app["rooms"]), 0)

    async def test_custom_codes(self):
        for bad in ["abc", "ab cd", "x" * 21, "has_underscore", "-lead-ing", "pi!zza1"]:
            b = await self.bot()
            await b.send(t="create", name="H", code=bad)
            self.assertEqual((await b.recv("hello", "error"))["t"], "error", bad)
        a, h = await self.host(code="pizza night")
        self.assertEqual(h["code"], "PIZZANIGHT")
        b = await self.bot()
        await b.send(t="create", name="Other", code="PizzaNight")
        self.assertIn("in use", (await b.recv("error"))["msg"])
        g, hg = await self.guest("pizzanight", "Bea")
        self.assertEqual(hg["code"], "PIZZANIGHT")

    async def test_names_cleaned_and_made_unique(self):
        a, h = await self.host(name="  Sam\u0007\n  ")
        self.assertEqual(h["name"], "Sam")
        b, hb = await self.guest(h["code"], "sam")
        self.assertEqual(hb["name"], "sam 2")
        b2 = await self.bot()
        await b2.send(t="join", code=h["code"], name="   ")
        self.assertEqual((await b2.recv("hello", "error"))["t"], "error")
        c, hc = await self.guest(h["code"], "X" * 50)
        self.assertEqual(len(hc["name"]), 16)

    async def test_table_is_capped(self):
        a, h = await self.host()
        for i in range(MAX_PLAYERS - 1):
            await self.guest(h["code"], f"P{i}")
        b = await self.bot()
        await b.send(t="join", code=h["code"], name="TooMany")
        self.assertEqual((await b.recv("hello", "error"))["t"], "error")

    async def test_host_only_controls_and_start_rules(self):
        a, h = await self.host()
        g, hg = await self.guest(h["code"], "Bea")
        for msg in ({"t": "start"}, {"t": "config", "cpus": 1}, {"t": "kick", "seat": 0}):
            await g.send(**msg)
            self.assertIn("host", (await g.recv("error"))["msg"])
        await a.send(t="config", cpus=MAX_PLAYERS)
        self.assertEqual((await a.recv("error"))["t"], "error")
        await a.send(t="config", cpus=True)
        self.assertEqual((await a.recv("error"))["t"], "error")

    async def test_one_human_needs_a_cpu_but_two_humans_do_not(self):
        a, h = await self.host()
        await a.send(t="start")
        self.assertIn("at least", (await a.recv("error"))["msg"])
        await a.send(t="config", cpus=1)
        await a.send(t="start")
        st = await a.recv("state", "error")
        self.assertEqual(st["t"], "state")
        self.assertEqual(st["names"], ["Host", "CPU 1"])

        a2, h2 = await self.host(name="One")
        g, _ = await self.guest(h2["code"], "Two")
        await a2.send(t="start")                      # 2 humans, 0 CPUs
        st = await a2.recv("state", "error")
        self.assertEqual(st["t"], "state")
        self.assertEqual(st["names"], ["One", "Two"])
        self.assertEqual(st["cpu"], [False, False])

    async def test_host_picks_cpus_and_start_effects_when_creating(self):
        a, h = await self.host(cpus=2, startEffects=False)
        lob = await a.recv("lobby")
        while lob["cpus"] != 2:
            lob = await a.recv("lobby")
        self.assertEqual((lob["cpus"], lob["startEffects"]), (2, False))
        b = await self.bot()
        await b.send(t="create", name="X", startEffects="yes")
        self.assertEqual((await b.recv("hello", "error"))["t"], "error")
        self.assertEqual(len(self.app["rooms"]), 1)      # the bad request created nothing

    async def test_losing_score_is_host_chosen_and_validated(self):
        a, h = await self.host(losingScore=120)
        lob = await a.recv("lobby")
        while lob["losingScore"] != 120:                      # first lobby message predates the host's settings
            lob = await a.recv("lobby")
        self.assertEqual(lob["losingScore"], 120)
        g, _ = await self.guest(h["code"], "Bea")
        await a.send(t="config", losingScore=500)
        lob = await g.recv("lobby")
        while lob["losingScore"] != 500:
            lob = await g.recv("lobby")
        self.assertEqual(lob["losingScore"], 500)             # everyone sees the change
        for bad in (49, 1001, 0, -5, "300", 100.5, True):
            await a.send(t="config", losingScore=bad)
            self.assertEqual((await a.recv("error"))["t"], "error", bad)
        await g.send(t="config", losingScore=100)
        self.assertIn("host", (await g.recv("error"))["msg"])
        for bad in (10, 5000, "x", False):
            b = await self.bot()
            await b.send(t="create", name="X", losingScore=bad)
            self.assertEqual((await b.recv("hello", "error"))["t"], "error", bad)
        default, hd = await self.host(name="Default")
        lob = await default.recv("lobby")
        self.assertEqual(lob["losingScore"], 300)             # unchanged default

    async def test_game_state_reports_the_start_effect_setting(self):
        for setting in (True, False):
            a, h = await self.host(cpus=1, startEffects=setting)
            await a.send(t="start")
            st = await a.recv("state")
            self.assertIs(st["startEffects"], setting)

    async def test_decks_are_host_chosen_validated_and_used(self):
        a, h = await self.host(cpus=1, decks=3)
        lob = await a.recv("lobby")
        while lob["decks"] != 3:
            lob = await a.recv("lobby")
        self.assertEqual((lob["decksMin"], lob["decksMax"]), (1, 8))
        for bad in (0, 9, -1, "2", 2.5, True):
            await a.send(t="config", decks=bad)
            self.assertEqual((await a.recv("error"))["t"], "error", bad)
        await a.send(t="config", decks=2)
        lob = await a.recv("lobby")
        while lob["decks"] != 2:
            lob = await a.recv("lobby")
        for bad in (0, 9, "x", False):
            b = await self.bot()
            await b.send(t="create", name="X", decks=bad)
            self.assertEqual((await b.recv("hello", "error"))["t"], "error", bad)
        g, _ = await self.guest(h["code"], "Bea")
        await g.send(t="config", decks=5)
        self.assertIn("host", (await g.recv("error"))["msg"])
        default, _ = await self.host(name="Default")
        lob = await default.recv("lobby")
        self.assertEqual(lob["decks"], 1)                      # default is one deck
        await a.send(t="start")
        st = await a.recv("state")
        self.assertEqual(st["decks"], 2)
        room = next(r for r in self.app["rooms"].values() if r.code == h["code"])
        total = len(room.game.deck) + sum(len(x) for x in room.game.hands) + len(room.game.pile)
        self.assertEqual(total, 2 * 54)                        # two full decks (52 cards + 2 jokers each) are in play

    async def test_cannot_join_after_start_and_settings_lock(self):
        a, h = await self.host(cpus=1)
        await a.send(t="start")
        await a.recv("state")
        b = await self.bot()
        await b.send(t="join", code=h["code"], name="Late")
        self.assertEqual((await b.recv("hello", "error"))["t"], "error")
        await a.send(t="config", cpus=2)
        self.assertEqual((await a.recv("error"))["t"], "error")

    async def test_kick_in_lobby(self):
        a, h = await self.host()
        g, hg = await self.guest(h["code"], "Bea")
        await a.send(t="kick", seat=1)
        self.assertEqual((await g.recv("kicked"))["t"], "kicked")
        self.assertTrue(await g.closed())
        g2 = await self.bot()
        await g2.send(t="rejoin", code=h["code"], token=hg["token"])
        self.assertEqual((await g2.recv("hello", "error"))["t"], "error")
        lob = a.last["lobby"]
        for _ in range(20):
            lob = await a.recv("lobby")
            if len(lob["players"]) == 1:
                break
        self.assertEqual(len(lob["players"]), 1)


class Abuse(Base):
    async def test_garbage_does_not_crash(self):
        b = await self.bot()
        for raw in ["not json", "[]", "42", '{"t": 5}', '{"t":"act"}', '{"t":"create","name":{}}',
                    '{"t":"join","code":[1],"name":"x"}', '{"t":"nope"}']:
            await b.ws.send_str(raw)
            self.assertEqual((await b.recv("error"))["t"], "error", raw)
        await b.send(t="ping")
        self.assertEqual((await b.recv("pong"))["t"], "pong")

    async def test_oversized_message_closes_the_socket(self):
        b = await self.bot()
        await b.ws.send_str("x" * 5000)
        self.assertTrue(await b.closed())

    async def test_code_guessing_is_rate_limited(self):
        b = await self.bot()
        for i in range(10):
            await b.send(t="join", code=f"AAA{i}", name="Guess")
            await b.recv("error")
        await b.send(t="join", code="AAAZ", name="Guess")
        self.assertIn("Too many", (await b.recv("error"))["msg"])
        # the budget applies to the address, not the connection
        b2 = await self.bot()
        await b2.send(t="join", code="AAAY", name="Guess")
        self.assertIn("Too many", (await b2.recv("error"))["msg"])

    async def test_message_flood_closes_the_socket(self):
        self.app["cfg"].msg_limit = 40
        b = await self.bot()
        for _ in range(60):
            await b.send(t="ping")
        self.assertTrue(await b.closed())

    async def test_room_creation_is_rate_limited(self):
        for i in range(8):
            await self.host(name=f"H{i}")
        b = await self.bot()
        await b.send(t="create", name="Nine")
        self.assertEqual((await b.recv("hello", "error"))["t"], "error")

    async def test_watch_only_screens_cannot_act(self):
        a, h = await self.host(cpus=1)
        w = await self.bot()
        await w.send(t="watch", code=h["code"])
        await w.recv("watching")
        await w.send(t="start")
        self.assertIn("watch-only", (await w.recv("error"))["msg"])


class Origin(Base):
    dev = False

    async def test_origin_check(self):
        with self.assertRaises(aiohttp.WSServerHandshakeError) as cm:
            await self.client.ws_connect("/ws", headers={"Origin": "https://evil.example"})
        self.assertEqual(cm.exception.status, 403)
        with self.assertRaises(aiohttp.WSServerHandshakeError):
            await self.client.ws_connect("/ws")           # no Origin at all
        ws = await self.client.ws_connect("/ws", headers={"Origin": "https://good.example"})
        await ws.send_str('{"t":"ping"}')
        self.assertEqual(json.loads((await ws.receive()).data)["t"], "pong")
        await ws.close()


class Play(Base):
    async def two_humans(self, **kw):
        a, h = await self.host(name="Ann", **kw)
        b, hb = await self.guest(h["code"], "Bo")
        await a.send(t="start")
        await a.recv("state")
        await b.recv("state")
        return a, b, h, hb

    async def test_full_round_between_two_humans_scores_correctly(self):
        a, b, h, hb = await self.two_humans()
        ra, rb = await asyncio.gather(autoplay(a), autoplay(b))
        self.assertEqual(ra["stage"] in ("round_over", "match_over"), True)
        self.assertEqual(ra["totals"], rb["totals"])
        self.assertEqual(sum(ra["wins"]), 1)
        winner = ra["view"]["winner"]
        self.assertEqual(ra["roundPoints"][winner], 0 if ra["view"]["handCounts"][winner] == 0 else ra["roundPoints"][winner])

    async def test_match_runs_to_the_losing_score_then_rematch_returns_to_lobby(self):
        a, b, h, hb = await self.two_humans()
        for _ in range(200):
            ra, rb = await asyncio.gather(autoplay(a), autoplay(b))
            if ra["stage"] == "match_over":
                break
            await a.send(t="next")
            await a.recv("state")
            await b.recv("state")
        self.assertEqual(ra["stage"], "match_over")
        self.assertTrue(ra["losers"])
        self.assertGreaterEqual(max(ra["totals"]), ra["losingScore"])
        self.assertEqual(min(ra["totals"]), ra["totals"][ra["matchWinners"][0]])
        await b.send(t="rematch")
        self.assertEqual((await b.recv("error"))["t"], "error")   # host only
        await a.send(t="rematch")
        lob = await a.recv("lobby")
        self.assertEqual(len(lob["players"]), 2)

    async def test_match_ends_at_the_hosts_losing_score(self):
        a, h = await self.host(name="Ann", startEffects=False, losingScore=50)
        g, _ = await self.guest(h["code"], "Bo")
        await a.send(t="start")
        await a.recv("state"); await g.recv("state")
        for _ in range(200):
            ra, rb = await asyncio.gather(autoplay(a), autoplay(g))
            self.assertEqual(ra["losingScore"], 50)
            if ra["stage"] == "match_over":
                break
            self.assertLess(max(ra["totals"]), 50)            # the match must not end early
            await a.send(t="next")
            await a.recv("state"); await g.recv("state")
        self.assertEqual(ra["stage"], "match_over")
        self.assertGreaterEqual(max(ra["totals"]), 50)

    async def test_cpus_fill_seats_and_play(self):
        a, h = await self.host(cpus=2)
        g, _ = await self.guest(h["code"], "Bea")
        await a.send(t="start")
        st = await a.recv("state")
        self.assertEqual(st["names"], ["Host", "Bea", "CPU 1", "CPU 2"])
        res = await asyncio.gather(autoplay(a), autoplay(g))
        self.assertEqual(res[0]["totals"], res[1]["totals"])

    async def test_cannot_act_out_of_turn_or_with_garbage(self):
        a, b, h, hb = await self.two_humans()
        st = a.last["state"]
        waiting = b if st["view"]["turn"] == 0 else a
        await waiting.send(t="act", action={"type": "draw"})
        self.assertIn("not your turn", (await waiting.recv("error"))["msg"].lower())
        mover = a if waiting is b else b
        for action in ({"type": "play", "index": 99}, {"type": "play", "index": "0"}, "draw", {"type": "x"}, None):
            await mover.send(t="act", action=action)
            self.assertEqual((await mover.recv("error"))["t"], "error", action)

    async def test_disconnected_player_is_covered_then_can_rejoin(self):
        a, b, h, hb = await self.two_humans()
        await b.ws.close()
        ra = await autoplay(a, timeout=20)             # B is autopiloted after the 0.3s grace
        self.assertIn(ra["stage"], ("round_over", "match_over"))
        b2 = await self.bot()
        await b2.send(t="rejoin", code=h["code"], token=hb["token"])
        hello = await b2.recv("hello", "error")
        self.assertEqual((hello["t"], hello["seat"]), ("hello", 1))
        st = await b2.recv("state")
        self.assertEqual(st["view"]["seat"], 1)
        self.assertIn("hand", st["view"])
        self.assertTrue(st["lines"])                    # the log is replayed for them

        bad = await self.bot()
        await bad.send(t="rejoin", code=h["code"], token="nope")
        self.assertEqual((await bad.recv("hello", "error"))["t"], "error")

    async def test_leaving_mid_game_hands_the_seat_to_a_cpu(self):
        a, b, h, hb = await self.two_humans()
        await b.send(t="leave")
        await b.recv("left")
        res = await autoplay(a)
        self.assertEqual(res["names"][1], "Bo (CPU)")
        self.assertEqual(res["cpu"][1], True)


class Privacy(Base):
    async def test_no_message_ever_contains_another_seats_cards(self):
        a, h = await self.host(name="Ann", cpus=1)
        b, _ = await self.guest(h["code"], "Bo")
        c, _ = await self.guest(h["code"], "Cy")
        w = await self.bot()
        await w.send(t="watch", code=h["code"])
        await w.recv("watching")
        await a.send(t="start")
        for bot in (a, b, c, w):
            await bot.recv("state")
        room = self.app["rooms"][h["code"]]
        players = [a, b, c]
        marks = [len(x.raw) for x in players + [w]]
        async with room.lock:
            # plant uniquely identifiable cards, then force a refresh of everybody's state
            for seat, hand in enumerate(room.game.hands):
                for i in range(len(hand)):
                    hand[i] = [f"SECRET{seat}X{i}", "Hearts"]
            await room._send_presence()
        for bot in players + [w]:
            await asyncio.sleep(0.1)
        seen = {}
        for idx, bot in enumerate(players):
            text = " ".join(bot.raw[marks[idx]:])
            seen[idx] = text
            self.assertIn(f"SECRET{idx}X0", text)           # sanity: it does get its own hand
            for other in range(4):
                if other != idx:
                    self.assertNotIn(f"SECRET{other}X", text, f"seat {idx} saw seat {other}'s cards")
        self.assertNotIn("SECRET", " ".join(w.raw[marks[3]:]))    # the table screen sees no hands at all

    async def test_tokens_are_only_sent_to_their_owner(self):
        a, h = await self.host(name="Ann")
        b, hb = await self.guest(h["code"], "Bo")
        await a.send(t="config", cpus=1)
        await asyncio.sleep(0.1)
        for bot, mine in ((a, h["token"]), (b, hb["token"])):
            other = hb["token"] if mine == h["token"] else h["token"]
            text = " ".join(bot.raw)
            self.assertNotIn(other, text)
            self.assertEqual(text.count(mine), 1)           # exactly once, in its own hello

    async def test_drawn_cards_are_only_visible_to_the_drawer(self):
        a, h = await self.host(name="Ann", startEffects=False)   # no start-card effect: the first move is a plain turn
        g, _ = await self.guest(h["code"], "Bo")        # two humans, so the first turn is always a person's
        await a.send(t="start")
        sa, sg = await a.recv("state"), await g.recv("state")
        mover, other, view = (a, g, sa) if sa["view"]["turn"] == 0 else (g, a, sg)
        seat = mover.last["state"]["view"]["seat"]
        before, before_other = len(mover.raw), len(other.raw)
        await mover.send(t="act", action={"type": "draw"})
        await asyncio.sleep(0.2)
        mine = [json.loads(r) for r in mover.raw[before:]]
        theirs = [json.loads(r) for r in other.raw[before_other:]]
        draws_mine = [e for m in mine if m["t"] == "state" for e in m["events"]
                      if e["kind"] == "draw" and e["seat"] == seat]
        draws_theirs = [e for m in theirs if m["t"] == "state" for e in m["events"]
                        if e["kind"] == "draw" and e["seat"] == seat]
        self.assertTrue(draws_mine and "cards" in draws_mine[0])
        self.assertTrue(draws_theirs and all("cards" not in e for e in draws_theirs))


if __name__ == "__main__":
    unittest.main()
