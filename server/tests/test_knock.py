"""The knock rule over the wire: Knock and call-out buttons, CPUs that forget, and privacy."""
import asyncio
import dataclasses
import os
import random
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", ".."))

from engine import Game
from rooms import Config
from test_slow import SlowBase

H = lambda f, s="Hearts": [f, s]


def rig(hands, top, turn=0):
    g = Game([[list(c) for c in h] for h in hands], [["9", "Clubs"]] * 12, list(top), False, random.Random(1))
    g.turn = turn
    return g


async def until(cond, timeout=5):
    end = asyncio.get_running_loop().time() + timeout
    while not cond():
        if asyncio.get_running_loop().time() > end:
            raise AssertionError("timed out")
        await asyncio.sleep(0.01)


class OverTheWire(SlowBase):
    async def table(self):
        host, hello, st = await self.create(seats=3)
        code = hello["code"]
        keys = list(st["invites"].values())
        b, hb, _ = await self.claim(code, keys[0], "Bea")
        c, hc, _ = await self.claim(code, keys[1], "Cy")
        room = self.room(code)
        room.game = rig([[H("5"), H("6")], [H("9"), H("3"), H("4", "Clubs")], [H("8"), H("2", "Clubs"), H("10")]], H("7"))
        room._cursor = len(room.game.events)
        return room, host, b, c

    async def act(self, bot, **action):
        await bot.send(t="act", action=action)
        await asyncio.sleep(0.05)

    async def test_forgot_to_knock_then_called_out_must_draw(self):
        room, host, bea, cy = await self.table()
        await self.act(host, type="play", index=0)                 # host is left with one card, says nothing
        await self.act(bea, type="play", index=0)                  # next player acts: deadline passes
        await self.act(cy, type="callout", target=0)               # Cy was watching
        self.assertEqual(room.game.drawOnly, [0])
        await self.act(cy, type="play", index=0)
        self.assertEqual(len(room.game.hands[0]), 1)               # the host's turn came: nothing is drawn for them
        await self.act(host, type="draw")                          # they have to press draw themselves
        self.assertEqual(len(room.game.hands[0]), 2)
        self.assertEqual(room.game.turn, 1)
        self.assertTrue(any("Cy calls out Me" in raw for raw in cy.raw))
        self.assertEqual(len(room.game.hands[2]), 2)               # (played one card) the caller was not penalised

    async def test_knocking_in_time_protects_you(self):
        room, host, bea, cy = await self.table()
        await self.act(host, type="play", index=0)
        await self.act(host, type="knock")
        await self.act(bea, type="play", index=0)
        await self.act(cy, type="callout", target=0)
        self.assertEqual(len(room.game.hands[0]), 1)
        self.assertEqual(room.game.drawOnly, [])

    async def test_calls_work_out_of_turn_and_do_not_touch_the_turn(self):
        room, host, bea, cy = await self.table()
        await self.act(cy, type="knock")                           # not Cy's turn: fine
        self.assertEqual(room.game.turn, 0)
        self.assertTrue(any("Cy knocks on the table" in raw for raw in host.raw))

    async def test_nothing_in_any_message_says_who_forgot(self):
        room, host, bea, cy = await self.table()
        await self.act(host, type="play", index=0)
        await self.act(bea, type="play", index=0)
        for bot in (host, bea, cy):
            for raw in bot.raw:
                self.assertNotIn("caught", raw)
                self.assertNotIn("watch", raw.replace("watching", ""))

    async def test_bad_calls_are_errors_not_crashes(self):
        room, host, bea, cy = await self.table()
        await host.send(t="act", action={"type": "callout", "target": "x"})
        self.assertEqual((await host.recv("error"))["t"], "error")
        await host.send(t="act", action={"type": "callout", "target": 0})
        self.assertEqual((await host.recv("error"))["t"], "error")


class Forgetting(SlowBase):
    async def cpu_plays_to_one(self, forget):
        await self.stop()
        await self.boot(dataclasses.replace(self.cfg, cpu_forget=forget))
        host, hello, st = await self.create(seats=1, cpus=1)
        room = self.room(hello["code"])
        room.game = rig([[H("9"), H("3"), H("4", "Clubs")], [H("5"), H("6")]], H("7"), turn=1)
        room.turnStart = 0
        room._wake.set()
        await until(lambda: room.game.turn == 0)
        return room

    async def test_a_cpu_that_rolls_a_lapse_does_not_knock(self):
        room = await self.cpu_plays_to_one(1.0)
        self.assertEqual(room.game.hands[1], [H("6")])
        self.assertFalse(room.game.knocked[1])

    async def test_a_cpu_that_remembers_knocks(self):
        room = await self.cpu_plays_to_one(0.0)
        self.assertTrue(room.game.knocked[1])


if __name__ == "__main__":
    unittest.main()
