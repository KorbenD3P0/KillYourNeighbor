"""Table chat: live and take-your-time games, table screens, history, limits."""
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from rooms import CHAT_BURST, CHAT_KEEP, CHAT_MAX
from test_server import Base
from test_slow import SlowBase


class LiveChat(Base):
    async def table(self):
        a, h = await self.host(name="Ann", cpus=0)
        b, _ = await self.guest(h["code"], "Bo")
        return a, b, h["code"]

    async def test_everyone_in_the_room_gets_a_message_with_the_sender_name(self):
        a, b, code = await self.table()
        w = await self.bot()
        await w.send(t="watch", code=code)
        await w.recv("watching")
        await a.send(t="chat", text="  hello   there  ")
        for who in (a, b, w):
            m = await who.recv("chat")
            self.assertEqual((m["name"], m["text"]), ("Ann", "hello there"))

    async def test_a_table_screen_cannot_talk(self):
        a, b, code = await self.table()
        w = await self.bot()
        await w.send(t="watch", code=code)
        await w.recv("watching")
        await w.send(t="chat", text="hi")
        self.assertIn("watch-only", (await w.recv("error"))["msg"])

    async def test_bad_text_is_refused_and_long_text_is_cut(self):
        a, b, code = await self.table()
        for bad in ("", "   ", "\u0007‮", 5, None):
            await a.send(t="chat", text=bad)
            self.assertEqual((await a.recv("error", "chat"))["t"], "error", bad)
        await a.send(t="chat", text="x" * 1000)
        self.assertEqual(len((await a.recv("chat"))["text"]), CHAT_MAX)

    async def test_flooding_is_slowed_down(self):
        a, b, code = await self.table()
        for _ in range(CHAT_BURST):
            await a.send(t="chat", text="spam")
        await a.send(t="chat", text="one too many")
        seen = []
        while True:
            m = await a.recv("chat", "error")
            seen.append(m["t"])
            if m["t"] == "error":
                self.assertIn("Slow down", m["msg"])
                break
        self.assertEqual(seen.count("chat"), CHAT_BURST)

    async def test_a_newcomer_and_a_returning_player_get_the_recent_history(self):
        a, b, code = await self.table()
        await a.send(t="chat", text="first")
        await b.recv("chat")
        c, _ = await self.guest(code, "Cy")
        log = await c.recv("chatlog")
        self.assertEqual([m["text"] for m in log["messages"]], ["first"])

    async def test_history_is_capped(self):
        a, b, code = await self.table()
        room = self.app["rooms"][code]
        for i in range(CHAT_KEEP + 20):
            room._add_chat("Ann", f"m{i}")
        self.assertEqual(len(room.chat), CHAT_KEEP)
        self.assertEqual(room.chat[-1]["text"], f"m{CHAT_KEEP + 19}")


class SlowChat(SlowBase):
    async def test_messages_survive_a_restart_and_reach_a_player_who_comes_back(self):
        a, hello, st = await self.create(seats=2, cpus=0)
        code = hello["code"]
        b, hb, _ = await self.claim(code, st["shareKey"], "Bo")
        await a.send(t="chat", text="your move whenever")
        await b.recv("chat")
        await self.stop()
        await self.boot()
        b2, _, _ = await self.back(code, hb["token"])
        log = b2.last.get("chatlog") or await b2.recv("chatlog")
        self.assertEqual([(m["name"], m["text"]) for m in log["messages"]], [("Me", "your move whenever")])


if __name__ == "__main__":
    unittest.main()
