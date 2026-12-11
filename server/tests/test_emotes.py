"""Emotes: one-tap reactions shown at a seat. Nothing is stored; the same rules as chat apply (mute, chat off, limits)."""
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from rooms import EMOTES, EMOTE_BURST
from test_server import Base


class Emotes(Base):
    async def table(self):
        a, h = await self.host(name="Ann", cpus=0)
        b, _ = await self.guest(h["code"], "Bo")
        return a, b, h["code"]

    async def test_everyone_at_the_table_and_a_table_screen_sees_it_at_the_senders_seat(self):
        a, b, code = await self.table()
        w = await self.bot()
        await w.send(t="watch", code=code)
        await w.recv("watching")
        await b.send(t="emote", emote="clap")
        for who in (a, b, w):
            m = await who.recv("emote")
            self.assertEqual((m["name"], m["emote"]), ("Bo", "clap"))
            self.assertIsNone(m["seat"])                      # no seats are dealt until the game starts; the name says who

    async def test_in_a_started_game_it_carries_the_seat(self):
        a, h = await self.host(name="Ann", cpus=1)
        await a.send(t="start")
        await a.recv("state")
        await a.send(t="emote", emote="wince")
        m = await a.recv("emote")
        self.assertEqual((m["seat"], m["name"], m["emote"]), (0, "Ann", "wince"))

    async def test_every_listed_reaction_is_accepted(self):
        a, b, code = await self.table()
        self.assertGreaterEqual(len(EMOTES), 6)
        for e in EMOTES[:EMOTE_BURST]:
            await a.send(t="emote", emote=e)
            self.assertEqual((await a.recv("emote"))["emote"], e)

    async def test_anything_else_is_refused(self):
        a, b, code = await self.table()
        for bad in ("<script>", "", None, 5, ["clap"], {"x": 1}, "CLAP"):
            await a.send(t="emote", emote=bad)
            self.assertIn("Unknown reaction", (await a.recv("error", "emote"))["msg"], bad)

    async def test_a_table_screen_cannot_react(self):
        a, b, code = await self.table()
        w = await self.bot()
        await w.send(t="watch", code=code)
        await w.recv("watching")
        await w.send(t="emote", emote="clap")
        self.assertIn("watch-only", (await w.recv("error"))["msg"])

    async def test_a_muted_player_and_chat_off_both_block_it(self):
        a, b, code = await self.table()
        await a.send(t="mute", seat=1, on=True)
        lb = await b.recv("lobby")
        while not lb["youMuted"]:
            lb = await b.recv("lobby")
        await b.send(t="emote", emote="fire")
        self.assertIn("muted", (await b.recv("error", "emote"))["msg"])
        await a.send(t="mute", seat=1, on=False)
        await a.send(t="chatoff", off=True)
        await a.send(t="emote", emote="fire")
        got = await a.recv("error", "emote")
        while got["t"] == "emote":
            got = await a.recv("error", "emote")
        self.assertIn("chat off", got["msg"])

    async def test_flooding_is_slowed_down(self):
        a, b, code = await self.table()
        for _ in range(EMOTE_BURST):
            await a.send(t="emote", emote="laugh")
        await a.send(t="emote", emote="laugh")
        seen = []
        while True:
            m = await a.recv("emote", "error")
            seen.append(m["t"])
            if m["t"] == "error":
                self.assertIn("Slow down", m["msg"])
                break
        self.assertEqual(seen.count("emote"), EMOTE_BURST)

    async def test_nothing_is_kept_for_latecomers(self):
        a, b, code = await self.table()
        await a.send(t="emote", emote="toast")
        await a.recv("emote")
        w = await self.bot()
        await w.send(t="watch", code=code)
        await w.recv("watching")
        log = await w.recv("chatlog")
        self.assertEqual(log["messages"], [])


if __name__ == "__main__":
    unittest.main()
