"""Host moderation of table chat: mute one player, or switch chat off for the table."""
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from test_server import Base
from test_slow import SlowBase


class Moderation(Base):
    async def lobby(self):
        a, h = await self.host(name="Ann", cpus=0)
        b, _ = await self.guest(h["code"], "Bo")
        c, _ = await self.guest(h["code"], "Cy")
        return a, b, c, h["code"]

    async def test_a_muted_player_cannot_talk_but_everyone_else_can(self):
        a, b, c, code = await self.lobby()
        await a.send(t="mute", seat=1, on=True)          # Bo
        lb = await b.recv("lobby")
        while not lb["youMuted"]:
            lb = await b.recv("lobby")
        await b.send(t="chat", text="hello?")
        self.assertIn("muted you", (await b.recv("error"))["msg"])
        await c.send(t="chat", text="hi all")
        self.assertEqual((await a.recv("chat"))["text"], "hi all")
        await a.send(t="mute", seat=1, on=False)
        await a.send(t="chat", text="sync")             # once Ann's own line comes back, the unmute has been applied
        while (await a.recv("chat"))["text"] != "sync":
            pass
        await b.send(t="chat", text="back")
        got = await a.recv("chat")
        while got["text"] != "back":
            got = await a.recv("chat")

    async def test_only_the_host_can_mute_and_not_themselves(self):
        a, b, c, code = await self.lobby()
        await b.send(t="mute", seat=2, on=True)
        self.assertIn("host", (await b.recv("error"))["msg"])
        await a.send(t="mute", seat=0, on=True)
        self.assertEqual((await a.recv("error"))["t"], "error")
        await a.send(t="mute", seat=9, on=True)
        self.assertEqual((await a.recv("error"))["t"], "error")
        await a.send(t="mute", seat=1, on="yes")
        self.assertEqual((await a.recv("error"))["t"], "error")

    async def test_only_the_host_sees_who_is_muted_and_the_muted_player_knows(self):
        a, b, c, code = await self.lobby()
        await a.send(t="mute", seat=1, on=True)
        lob = await a.recv("lobby")
        while not any(p.get("muted") for p in lob["players"]):
            lob = await a.recv("lobby")
        self.assertEqual([p["name"] for p in lob["players"] if p["muted"]], ["Bo"])
        lb = await b.recv("lobby")
        while not lb["youMuted"]:
            lb = await b.recv("lobby")
        self.assertTrue(all("muted" not in p for p in lb["players"]))
        await a.send(t="start")
        sa = await a.recv("state")
        while sa["stage"] != "round":
            sa = await a.recv("state")
        self.assertEqual(sa["muted"], [1])
        sb = b.last["state"] if "state" in b.last else await b.recv("state")
        self.assertNotIn("muted", sb)
        self.assertTrue(sb["youMuted"])

    async def test_chat_off_silences_everyone_until_the_host_turns_it_back_on(self):
        a, b, c, code = await self.lobby()
        await a.send(t="chatoff", off=True)
        note = await b.recv("chat")
        self.assertTrue(note["system"])
        await b.send(t="chat", text="anyone?")
        self.assertIn("turned chat off", (await b.recv("error"))["msg"])
        await a.send(t="chat", text="not even me")
        self.assertEqual((await a.recv("error"))["t"], "error")
        await b.send(t="chatoff", off=False)
        self.assertIn("host", (await b.recv("error"))["msg"])
        await a.send(t="chatoff", off=False)
        self.assertIn("back on", (await b.recv("chat"))["text"])
        await b.send(t="chat", text="yay")
        m = await c.recv("chat")
        while m["text"] != "yay":
            m = await c.recv("chat")


class SlowModeration(SlowBase):
    async def test_mutes_and_chat_off_survive_a_restart(self):
        a, hello, st = await self.create(seats=2, cpus=0)
        code = hello["code"]
        b, hb, _ = await self.claim(code, st["shareKey"], "Bo")
        await a.send(t="mute", seat=1, on=True)
        await a.send(t="chatoff", off=True)
        await b.recv("chat")
        await self.stop()
        await self.boot()
        b2, _, st2 = await self.back(code, hb["token"])
        self.assertTrue(st2["youMuted"])
        self.assertTrue(st2["chatOff"])
        a2, _, sa2 = await self.back(code, hello["token"])
        self.assertEqual(sa2["muted"], [1])


if __name__ == "__main__":
    unittest.main()
