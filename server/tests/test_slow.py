"""Tests for "take your time" games: people join, play a turn, disconnect, and come back later."""
import asyncio
import dataclasses
import json
import os
import shutil
import stat
import sys
import tempfile
import time
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from aiohttp.test_utils import TestClient, TestServer

from cpu import choose_action
from rooms import Config, MAX_PLAYERS
from server import make_app
from test_server import Bot


class SlowBase(unittest.IsolatedAsyncioTestCase):
    cfg = Config(cpu_delay=0, cpu_forget=0, callout_window=0, grace=0.3, msg_limit=100000)

    async def asyncSetUp(self):
        self.tmp = tempfile.mkdtemp(prefix="kyn-test-")
        self.addCleanup(shutil.rmtree, self.tmp, ignore_errors=True)
        self.client = None
        await self.boot()

    async def boot(self, cfg=None):
        """Start (or restart) the server on the same data folder."""
        self.app = make_app(dataclasses.replace(cfg or self.cfg), dev=True, data_dir=self.tmp)
        self.client = TestClient(TestServer(self.app))
        await self.client.start_server()

    async def stop(self):
        if self.client is not None:
            await self.client.close()
            self.client = None

    async def asyncTearDown(self):
        await self.stop()

    async def bot(self):
        return Bot(await self.client.ws_connect("/ws"))

    async def create(self, name="Me", **kw):
        kw.setdefault("seats", 3)
        kw.setdefault("cpus", 0)
        b = await self.bot()
        await b.send(t="create", name=name, mode="slow", **kw)
        hello = await b.recv("hello", "error")
        self.assertEqual(hello["t"], "hello", hello)
        state = await b.recv("state")
        return b, hello, state

    async def claim(self, code, key, name):
        b = await self.bot()
        await b.send(t="claim", code=code, key=key, name=name)
        hello = await b.recv("hello", "error")
        if hello["t"] == "error":
            return b, hello, None
        return b, hello, await b.recv("state")

    async def back(self, code, token):
        b = await self.bot()
        await b.send(t="rejoin", code=code, token=token)
        hello = await b.recv("hello", "error")
        self.assertEqual(hello["t"], "hello", hello)
        return b, hello, await b.recv("state")

    def room(self, code):
        return self.app["rooms"][code]

    async def settle(self, code, n=0):
        """Wait until only `n` sockets are attached (a closed phone is noticed asynchronously)."""
        for _ in range(200):
            if self.room(code).connected_count() == n:
                return
            await asyncio.sleep(0.01)
        self.fail("connections did not settle")


class Creating(SlowBase):
    async def test_game_starts_at_once_with_open_seats_and_private_invites(self):
        a, hello, st = await self.create(seats=3, cpus=1)
        self.assertEqual(st["stage"], "round")                       # no lobby: the host can play right away
        self.assertEqual(st["mode"], "slow")
        self.assertEqual(st["names"][0], "Me")
        self.assertEqual(st["names"][1:], ["Seat 2", "Seat 3", "CPU 1"])
        self.assertEqual(st["open"], [1, 2])
        self.assertEqual(sorted(st["invites"]), ["1", "2"])         # the host is handed the keys...
        self.assertGreaterEqual(len(st["view"]["hand"]), 7)   # a forced opening draw can add cards
        code = hello["code"]
        # ...and the public code alone cannot be used to sit down
        g = await self.bot()
        await g.send(t="join", code=code, name="Sneak")
        self.assertEqual((await g.recv("hello", "error"))["t"], "error")
        w = await self.bot()
        await w.send(t="watch", code=code)
        ws = await w.recv("state")
        self.assertNotIn("invites", ws)                              # a table screen never sees keys
        self.assertNotIn("hand", ws["view"])

    async def test_bad_settings_are_refused_and_create_nothing(self):
        for kw in ({"seats": 0}, {"seats": MAX_PLAYERS + 1}, {"seats": "3"}, {"seats": True},
                   {"seats": 1, "cpus": 0},                           # one person alone is not a game
                   {"seats": 4, "cpus": 3}, {"turnLimit": 5}, {"turnLimit": "24"}, {"mode": "weird"}):
            b = await self.bot()
            msg = {"t": "create", "name": "X", "mode": "slow", "seats": 3, "cpus": 0}
            msg.update(kw)
            await b.send(**msg)
            self.assertEqual((await b.recv("hello", "error"))["t"], "error", kw)
        self.assertEqual(len(self.app["rooms"]), 0)

    async def test_six_people_can_sit_at_one_table(self):
        a, hello, st = await self.create(seats=MAX_PLAYERS, cpus=0)
        self.assertEqual(len(st["names"]), MAX_PLAYERS)
        self.assertEqual(len(st["invites"]), MAX_PLAYERS - 1)


class Resilience(SlowBase):
    async def test_an_unusable_save_folder_disables_slow_games_but_not_live_ones(self):
        await self.stop()
        blocker = os.path.join(self.tmp, "not-a-folder")
        with open(blocker, "w") as f:
            f.write("x")
        self.app = make_app(dataclasses.replace(self.cfg), dev=True, data_dir=os.path.join(blocker, "inside"))
        self.client = TestClient(TestServer(self.app))
        await self.client.start_server()
        b = await self.bot()
        await b.send(t="create", name="X", mode="slow", seats=2)
        self.assertIn("unavailable", (await b.recv("hello", "error"))["msg"])
        live = await self.bot()
        await live.send(t="create", name="Live")
        self.assertEqual((await live.recv("hello", "error"))["t"], "hello")

    async def test_a_failing_disk_does_not_stop_a_game(self):
        a, hello, st = await self.create(seats=1, cpus=2)
        room = self.room(code := hello["code"])
        room.store.save = lambda *args, **kw: (_ for _ in ()).throw(OSError("disk full"))
        await a.send(t="act", action=choose_action(room.game.view(0)) if room.game.turn == 0 else {"type": "draw"})
        await asyncio.sleep(0.2)
        await a.ws.close()
        await self.settle(code)
        self.assertIn(code, self.app["rooms"])


class Claiming(SlowBase):
    async def test_an_invitation_works_once_and_the_host_never_learns_the_new_token(self):
        a, hello, st = await self.create(seats=3)
        code = hello["code"]
        key = st["invites"]["1"]
        g, ghello, gst = await self.claim(code, key, "Aunt")
        self.assertEqual(ghello["seat"], 1)
        self.assertEqual(gst["names"][1], "Aunt")
        self.assertGreaterEqual(len(gst["view"]["hand"]), 7)
        self.assertNotIn("invites", gst)                              # a guest holds no keys
        self.assertNotIn(ghello["token"], "".join(a.raw))             # the host cannot sit in her seat
        self.assertNotIn(key, ghello["token"])
        again, err, _ = await self.claim(code, key, "Thief")           # the key is spent
        self.assertEqual(err["t"], "error")
        host_state = await a.recv("state")
        while host_state["names"][1] != "Aunt":
            host_state = await a.recv("state")
        self.assertEqual(host_state["open"], [2])
        self.assertEqual(list(host_state["invites"]), ["2"])
        self.assertTrue(host_state["connected"][1])

    async def test_wrong_keys_and_wrong_codes_are_refused_and_rate_limited(self):
        a, hello, st = await self.create(seats=2)
        code = hello["code"]
        for bad in ("nope", "", None, 5, st["invites"]["1"][::-1]):
            b, err, _ = await self.claim(code, bad, "X")
            self.assertEqual(err["t"], "error", bad)
            await b.ws.close()
        for _ in range(10):
            b = await self.bot()
            await b.send(t="claim", code=code, key="wrong-key", name="X")
            await b.recv("error")
            await b.ws.close()
        b = await self.bot()
        await b.send(t="claim", code=code, key=st["invites"]["1"], name="Aunt")
        self.assertIn("Too many", (await b.recv("hello", "error"))["msg"])      # guessing keys is throttled

    async def test_a_live_game_cannot_be_claimed(self):
        b = await self.bot()
        await b.send(t="create", name="Live")
        code = (await b.recv("hello"))["code"]
        c, err, _ = await self.claim(code, "anything", "X")
        self.assertEqual(err["t"], "error")


class OneAtATime(SlowBase):
    async def test_a_whole_round_is_played_with_only_one_person_connected_at_a_time(self):
        a, hello, st = await self.create(seats=3, cpus=0, losingScore=50)
        code = hello["code"]
        tokens = {0: hello["token"]}
        keys = {int(k): v for k, v in st["invites"].items()}
        names = {1: "Aunt", 2: "Dad"}
        await a.ws.close()
        await self.settle(code)
        moves = 0
        seats_used = set()
        for _ in range(3000):
            room = self.room(code)
            if room.stage != "round":
                break
            seat = room.game.turn
            if seat in tokens:
                bot, h, m = await self.back(code, tokens[seat])
            else:
                bot, h, m = await self.claim(code, keys[seat], names[seat])
                self.assertIsNotNone(m, h)
                tokens[seat] = h["token"]
            self.assertEqual(m["view"]["turn"], seat)
            self.assertEqual(len(self.room(code).players) and room.connected_count(), 1)   # nobody else is online
            await bot.send(t="act", action=choose_action(m["view"]))
            await bot.recv("state")
            moves += 1
            seats_used.add(seat)
            await bot.ws.close()
            await self.settle(code)
        self.assertIn(self.room(code).stage, ("round_over", "match_over"))
        self.assertEqual(seats_used, {0, 1, 2})
        self.assertGreater(moves, 10)

    async def test_nothing_is_played_for_an_absent_player_without_a_turn_limit(self):
        a, hello, st = await self.create(seats=2)
        code = hello["code"]
        room = self.room(code)
        room.game.turn = 1                     # the open seat is up; nobody has claimed it
        room._wake.set()
        before = len(room.game.events)
        await asyncio.sleep(0.8)               # well past the 0.3 s live-game grace period
        self.assertEqual((room.game.turn, len(room.game.events)), (1, before))
        await a.ws.close()
        await self.settle(code)
        room.game.turn = 0                     # the host is up and has gone away
        room._wake.set()
        await asyncio.sleep(0.8)
        self.assertEqual((room.game.turn, len(room.game.events)), (0, before))
        b, h, m = await self.back(code, hello["token"])   # still their turn, same hand, when they return
        self.assertEqual(m["view"]["turn"], 0)
        self.assertEqual(m["view"]["hand"], room.game.hands[0])

    async def test_a_returning_player_gets_what_happened_while_they_were_away(self):
        a, hello, st = await self.create(seats=2, cpus=1)
        code = hello["code"]
        await a.ws.close()
        await self.settle(code)
        room = self.room(code)
        g, gh, gst = await self.claim(code, list(room.invites.values())[0], "Aunt")
        for _ in range(60):                    # she plays until it is the host's turn, then leaves
            if self.room(code).stage != "round" or self.room(code).game.turn == 0:
                break
            m = g.last["state"] if self.room(code).game.turn == 1 else None
            m = await g.recv("state") if m is None else m
            if m["view"]["turn"] == 1:
                await g.send(t="act", action=choose_action(m["view"]))
                await g.recv("state")
        await g.ws.close()
        await self.settle(code)
        b, h, m = await self.back(code, hello["token"])
        self.assertTrue(m["lines"], "the host is shown the moves made while away")


class TurnLimit(SlowBase):
    cfg = Config(cpu_delay=0, cpu_forget=0, callout_window=0, grace=0.3, msg_limit=100000, turn_hour=0.03)   # "12 hours" is 0.36 seconds

    async def test_an_overdue_turn_is_played_by_a_cpu_once_not_forever(self):
        a, hello, st = await self.create(seats=2, turnLimit=12)
        code = hello["code"]
        self.assertEqual(st["turnLimit"], 12)
        self.assertIsNotNone(st["turnSecondsLeft"])
        room = self.room(code)
        await a.ws.close()
        await self.settle(code)
        room.game.turn = 1
        room._wake.set()
        start = len(room.game.events)
        for _ in range(100):
            await asyncio.sleep(0.05)
            if len(room.game.events) > start:
                break
        self.assertGreater(len(room.game.events), start, "the unclaimed seat's overdue turn was played")
        # with two people seats and nobody acting, the game keeps moving one overdue turn at a time
        events = len(room.game.events)
        await asyncio.sleep(1.5)
        self.assertGreater(len(room.game.events), events)
        self.assertFalse(any(p.autopilot for p in room.players))      # nobody was put on permanent autopilot

    async def test_the_clock_resets_after_each_move(self):
        a, hello, st = await self.create(seats=2, turnLimit=72)       # 72 "hours" = 2.2 s
        code = hello["code"]
        room = self.room(code)
        room.game.turn = 0
        room.turnStart = time.time() - 1.5
        room._wake.set()
        m = await a.recv("state")
        await a.send(t="act", action=choose_action(room.game.view(0)))
        m = await a.recv("state")
        self.assertGreater(m["turnSecondsLeft"], 1)


class HostTools(SlowBase):
    async def test_host_can_have_a_cpu_play_someone_elses_turn(self):
        a, hello, st = await self.create(seats=2)
        code = hello["code"]
        room = self.room(code)
        g, gh, gst = await self.claim(code, list(room.invites.values())[0], "Aunt")
        room.game.turn = 1
        room._wake.set()
        await g.send(t="skip")
        self.assertIn("host", (await g.recv("error"))["msg"])         # only the host may
        before = len(room.game.events)
        await a.send(t="skip")
        for _ in range(100):
            if len(room.game.events) > before:
                break
            await asyncio.sleep(0.02)
        self.assertGreater(len(room.game.events), before)
        await a.send(t="skip")                                         # now it is not an away seat's turn... or is: either way no crash
        await asyncio.sleep(0.1)

    async def test_reset_seat_signs_out_the_old_holder_and_hands_the_seat_to_a_new_link(self):
        a, hello, st = await self.create(seats=2)
        code = hello["code"]
        g, gh, gst = await self.claim(code, st["invites"]["1"], "Aunt")
        old_hand = [list(c) for c in self.room(code).game.hands[1]]
        await g.send(t="reissue", seat=1)
        self.assertIn("host", (await g.recv("error"))["msg"])
        await a.send(t="reissue", seat=0)
        self.assertEqual((await a.recv("error"))["t"], "error")        # not your own seat
        await a.send(t="reissue", seat=1)
        self.assertEqual((await g.recv("kicked"))["t"], "kicked")
        room = self.room(code)
        self.assertEqual(room.names[1], "Seat 2")
        new_key = list(room.invites.values())[0]
        old, err, _ = await self.claim(code, st["invites"]["1"], "Aunt")   # the old key is dead
        self.assertEqual(err["t"], "error")
        late = await self.bot()
        await late.send(t="rejoin", code=code, token=gh["token"])      # so is the old token
        self.assertEqual((await late.recv("hello", "error"))["t"], "error")
        n, nh, nst = await self.claim(code, new_key, "Aunt (new phone)")
        self.assertEqual(nst["view"]["hand"], old_hand)                # the game carries on with the same cards

    async def test_an_unused_seat_can_be_given_to_a_cpu(self):
        a, hello, st = await self.create(seats=3)
        code = hello["code"]
        await a.send(t="kick", seat=2)
        st2 = await a.recv("state")
        while not st2["cpu"][2]:
            st2 = await a.recv("state")
        self.assertEqual(st2["open"], [1])
        self.assertEqual(list(st2["invites"]), ["1"])
        self.assertEqual(self.room(code).names[2], "Seat 3 (CPU)")

    async def test_anyone_seated_can_start_the_next_round_and_a_rematch(self):
        a, hello, st = await self.create(seats=2, cpus=0, losingScore=50)
        code = hello["code"]
        g, gh, gst = await self.claim(code, st["invites"]["1"], "Aunt")
        room = self.room(code)
        bots = {0: a, 1: g}
        for _ in range(3000):
            if room.stage != "round":
                break
            seat = room.game.turn
            bots[seat].last.pop("state", None)
            await bots[seat].send(t="act", action=choose_action(room.game.view(seat)))
            await bots[seat].recv("state")
        self.assertIn(room.stage, ("round_over", "match_over"))
        await asyncio.sleep(0.2)                                        # everything from the last move has been delivered
        while not g.q.empty():
            g.q.get_nowait()                                            # so nothing stale can be mistaken for the answer
        if room.stage == "round_over":
            await g.send(t="next")                                      # a guest, not the host
            m = await g.recv("state", "error")
            self.assertEqual((m["t"], m["stage"], m["round"]), ("state", "round", 2))
        else:
            await g.send(t="rematch")
            m = await g.recv("state", "error")
            self.assertEqual((m["t"], m["stage"], m["round"], m["totals"]), ("state", "round", 1, [0, 0]))


class Saving(SlowBase):
    async def play_a_few(self, code, tokens, n):
        for _ in range(n):
            room = self.room(code)
            if room.stage != "round":
                return
            seat = room.game.turn
            if seat not in tokens:
                if room.isCpu[seat]:
                    await asyncio.sleep(0.02)
                    continue
                return
            bot, h, m = await self.back(code, tokens[seat])
            await bot.send(t="act", action=choose_action(m["view"]))
            await bot.recv("state")
            await bot.ws.close()
            await self.settle(code)

    async def test_games_survive_a_server_restart_with_everything_intact(self):
        a, hello, st = await self.create(seats=3, cpus=1)
        code = hello["code"]
        g, gh, gst = await self.claim(code, st["invites"]["1"], "Aunt")
        tokens = {0: hello["token"], 1: gh["token"]}
        await a.ws.close(); await g.ws.close()
        await self.settle(code)
        await self.play_a_few(code, tokens, 12)
        before = self.room(code).to_dict()
        hands = [[list(c) for c in h] for h in self.room(code).game.hands]
        await self.stop()                                   # the server goes down...
        await self.boot()                                   # ...and comes back on the same folder
        self.assertIn(code, self.app["rooms"])
        after = self.room(code).to_dict()
        for key in ("names", "isCpu", "totals", "wins", "stage", "players", "invites", "game", "decks", "turnLimit"):
            self.assertEqual(json.dumps(before[key], sort_keys=True), json.dumps(after[key], sort_keys=True), key)
        b, bh, bm = await self.back(code, hello["token"])   # the host's old token still works
        self.assertEqual(bm["view"]["hand"], hands[0])
        c, ch, cm = await self.back(code, gh["token"])
        self.assertEqual(cm["view"]["hand"], hands[1])
        k, kh, km = await self.claim(code, list(self.room(code).invites.values())[0], "Dad")   # an unused invitation still works
        self.assertIsNotNone(km, kh)
        self.assertEqual(self.room(code).humanAt[2].name, "Dad")

    async def test_the_game_keeps_going_after_a_restart(self):
        a, hello, st = await self.create(seats=1, cpus=2)       # just the host and two CPUs
        code = hello["code"]
        await a.ws.close()
        await self.settle(code)
        await self.stop()
        await self.boot()
        b, bh, bm = await self.back(code, hello["token"])
        room = self.room(code)
        for _ in range(3000):
            if room.stage != "round":
                break
            if room.game.turn == 0:
                await b.send(t="act", action=choose_action(room.game.view(0)))
            await asyncio.sleep(0.005)
        self.assertNotEqual(room.stage, "round")

    async def test_saved_files_are_private_and_cleaned_up(self):
        a, hello, st = await self.create(seats=2)
        code = hello["code"]
        path = os.path.join(self.tmp, code + ".json")
        self.assertTrue(os.path.exists(path))
        self.assertEqual(stat.S_IMODE(os.stat(path).st_mode), 0o600)
        self.assertEqual(stat.S_IMODE(os.stat(self.tmp).st_mode), 0o700)
        self.assertFalse([f for f in os.listdir(self.tmp) if f.endswith(".tmp")])
        g, gh, gst = await self.claim(code, st["invites"]["1"], "Aunt")
        await a.send(t="leave")
        await g.send(t="leave")
        for _ in range(100):
            if not os.path.exists(path):
                break
            await asyncio.sleep(0.02)
        self.assertFalse(os.path.exists(path), "a finished-with game leaves no file behind")
        self.assertEqual(len(self.app["rooms"]), 0)

    async def test_stale_games_are_deleted(self):
        a, hello, st = await self.create(seats=2)
        code = hello["code"]
        room = self.room(code)
        self.assertFalse(await room.tick(time.monotonic()))
        room.touched_wall = time.time() - 15 * 24 * 3600
        self.assertTrue(await room.tick(time.monotonic()))
        await room.close("This game timed out.")
        self.assertFalse(os.path.exists(os.path.join(self.tmp, code + ".json")))

    async def test_an_empty_slow_game_is_not_closed_for_being_empty(self):
        a, hello, st = await self.create(seats=2)
        code = hello["code"]
        await a.ws.close()
        await self.settle(code)
        self.assertFalse(await self.room(code).tick(time.monotonic() + 10 * 24 * 3600))   # a week and a half with nobody online

    async def test_damaged_files_are_skipped_without_stopping_the_server(self):
        a, hello, st = await self.create(seats=2)
        code = hello["code"]
        await self.stop()
        with open(os.path.join(self.tmp, "ZZZZZZ.json"), "w") as f:
            f.write("{ this is not json")
        with open(os.path.join(self.tmp, "YYYYYY.json"), "w") as f:
            json.dump({"code": "YYYYYY", "version": 1, "mode": "slow", "game": {"hands": 5}}, f)
        with open(os.path.join(self.tmp, "XXXXXX.json"), "w") as f:
            json.dump({"code": "WRONGNAME"}, f)
        await self.boot()
        self.assertEqual(list(self.app["rooms"]), [code])           # the good game is back; the bad ones are ignored


class Privacy(SlowBase):
    async def test_each_person_only_ever_receives_their_own_hand_and_only_the_host_gets_keys(self):
        a, hello, st = await self.create(seats=3)
        code = hello["code"]
        g, gh, gst = await self.claim(code, st["invites"]["1"], "Aunt")
        d, dh, dst = await self.claim(code, st["invites"]["2"], "Dad")
        room = self.room(code)
        bots = {0: a, 1: g, 2: d}
        for _ in range(40):
            if room.stage != "round":
                break
            seat = room.game.turn
            bots[seat].last.pop("state", None)
            await bots[seat].send(t="act", action=choose_action(room.game.view(seat)))
            await bots[seat].recv("state")
        secrets_of = {0: hello["token"], 1: gh["token"], 2: dh["token"]}
        keys = set(st["invites"].values())
        for seat, bot in bots.items():
            traffic = "".join(bot.raw)
            for other, token in secrets_of.items():
                if other != seat:
                    self.assertNotIn(token, traffic, f"seat {seat} was sent seat {other}'s token")
            for raw in bot.raw:
                msg = json.loads(raw)
                if msg["t"] != "state":
                    continue
                self.assertEqual(raw.count('"hand"'), 1, "exactly one hand, the viewer's own")
                if seat != 0:
                    self.assertNotIn("invites", msg)
        self.assertTrue(any(k in "".join(a.raw) for k in keys))         # the host did get the keys
        for seat in (1, 2):
            self.assertFalse(any(k in "".join(bots[seat].raw) for k in keys))


if __name__ == "__main__":
    unittest.main()
