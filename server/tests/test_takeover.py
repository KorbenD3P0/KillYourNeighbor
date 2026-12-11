"""A person takes over a CPU's seat mid-game and keeps its hand, points and wins."""
import asyncio
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from rooms import MAX_PLAYERS
from test_server import Base, autoplay
from test_slow import SlowBase


class LiveTakeover(Base):
    async def started(self, cpus=1):
        a, h = await self.host(name="Ann", cpus=cpus)
        b, _ = await self.guest(h["code"], "Bo")
        await a.send(t="start")
        st = await a.recv("state")
        return a, b, h["code"], st

    async def test_only_the_host_is_given_takeover_links(self):
        a, b, code, st = await self.started()
        st = a.last["state"]
        self.assertEqual(list(st["takeovers"]), ["2"])           # seat 2 is the CPU
        bs = b.last.get("state") or await b.recv("state")
        self.assertNotIn("takeovers", bs)
        w = await self.bot()
        await w.send(t="watch", code=code)
        self.assertNotIn("takeovers", await w.recv("state"))

    async def test_a_person_takes_the_cpu_seat_with_its_hand_and_score(self):
        a, b, code, st = await self.started()
        room = self.app["rooms"][code]
        room.totals[2], room.wins[2] = 45, 2
        hand = [list(c) for c in room.game.hands[2]]
        key = a.last["state"]["takeovers"]["2"]
        c = await self.bot()
        await c.send(t="claim", code=code, key=key, name="Cy")
        hello = await c.recv("hello", "error")
        self.assertEqual((hello["t"], hello["seat"], hello["host"]), ("hello", 2, False))
        st = await c.recv("state")
        self.assertEqual(st["view"]["hand"], hand)
        self.assertEqual((st["names"][2], st["totals"][2], st["wins"][2], st["cpu"][2]), ("Cy", 45, 2, False))
        self.assertEqual(room.takeovers, {})                      # the link was used up
        note = await a.recv("chat")
        self.assertIn("Cy took over CPU 1", note["text"])

    async def test_the_link_works_once_and_not_for_a_human_seat(self):
        a, b, code, st = await self.started()
        key = a.last["state"]["takeovers"]["2"]
        c = await self.bot()
        await c.send(t="claim", code=code, key=key, name="Cy")
        await c.recv("hello")
        d = await self.bot()
        await d.send(t="claim", code=code, key=key, name="Dee")
        self.assertEqual((await d.recv("hello", "error"))["t"], "error")

    async def test_a_seat_that_leaves_becomes_takeable(self):
        a, b, code, st = await self.started(cpus=0)
        self.assertNotIn("takeovers", a.last["state"])
        await b.send(t="leave")
        await b.recv("left")
        st = await a.recv("state")
        while "takeovers" not in st:
            st = await a.recv("state")
        self.assertEqual(list(st["takeovers"]), ["1"])

    async def test_renew_replaces_the_link(self):
        a, b, code, st = await self.started()
        old = a.last["state"]["takeovers"]["2"]
        await a.send(t="renew", seat=2)
        st = await a.recv("state")
        while st["takeovers"]["2"] == old:         # older states may still be queued ahead of the new one
            st = await a.recv("state")
        c = await self.bot()
        await c.send(t="claim", code=code, key=old, name="Cy")
        self.assertEqual((await c.recv("hello", "error"))["t"], "error")
        await b.send(t="renew", seat=2)
        self.assertIn("host", (await b.recv("error"))["msg"])

    async def test_no_links_in_the_lobby(self):
        a, h = await self.host(cpus=1)
        c = await self.bot()
        await c.send(t="claim", code=h["code"], key="anything", name="Cy")
        self.assertEqual((await c.recv("hello", "error"))["t"], "error")

    async def test_the_cpu_does_not_move_for_a_seat_a_person_just_took(self):
        a, b, code, st = await self.started()
        room = self.app["rooms"][code]
        from rooms import Player
        async with room.lock:                       # the CPU driver is now queued behind us, about to play seat 2
            room.game.turn = 2
            room._wake.set()
            await asyncio.sleep(0.05)
            before = len(room.game.hands[2]), len(room.game.pile)
            p = Player("Cy")                        # ...and a person takes the seat in the same instant
            p.seat = 2
            room.isCpu[2], room.humanAt[2] = False, p
            room.players.append(p)
        await asyncio.sleep(0.3)
        self.assertEqual(room.game.turn, 2)
        self.assertEqual((len(room.game.hands[2]), len(room.game.pile)), before)


    async def test_a_rematch_counts_only_real_cpus(self):
        a, b, code, st = await self.started(cpus=2)
        key = a.last["state"]["takeovers"]["2"]
        c = await self.bot()
        await c.send(t="claim", code=code, key=key, name="Cy")
        await c.recv("hello")
        room = self.app["rooms"][code]
        room.stage = "match_over"
        await a.send(t="rematch")
        lob = await a.recv("lobby")
        self.assertEqual((lob["cpus"], len(lob["players"])), (1, 3))


class SlowTakeover(SlowBase):
    async def test_a_cpu_seat_can_be_taken_and_survives_a_restart(self):
        a, hello, st = await self.create(seats=2, cpus=1)
        code = hello["code"]
        self.assertEqual(list(st["takeovers"]), ["2"])
        b, hb, bst = await self.claim(code, st["shareKey"], "Bo")
        self.assertNotIn("takeovers", bst)
        c, hc, cst = await self.claim(code, st["takeovers"]["2"], "Cy")
        self.assertEqual((hc["seat"], cst["names"][2]), (2, "Cy"))
        await self.stop()
        await self.boot()
        c2, hc2, st2 = await self.back(code, hc["token"])
        self.assertEqual(st2["names"][2], "Cy")
        self.assertFalse(st2["cpu"][2])

    async def test_takeover_links_survive_a_restart(self):
        a, hello, st = await self.create(seats=2, cpus=1)
        code, key = hello["code"], st["takeovers"]["2"]
        await self.stop()
        await self.boot()
        c, hc, cst = await self.claim(code, key, "Cy")
        self.assertEqual(hc["t"], "hello")


if __name__ == "__main__":
    unittest.main()
