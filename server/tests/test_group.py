"""One link for the whole group: each person who opens it takes the next open seat."""
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from test_slow import SlowBase


class GroupLink(SlowBase):
    async def test_people_fill_seats_in_the_order_they_arrive(self):
        host, hello, st = await self.create(seats=4)
        code, key = hello["code"], st["shareKey"]
        self.assertTrue(key)
        got = []
        for name in ("Aunt", "Dad", "Sis"):
            b, h, state = await self.claim(code, key, name)
            self.assertEqual(h["t"], "hello", h)
            got.append(h["seat"])
            self.assertNotIn("shareKey", state)         # only the host ever holds a link
            self.assertNotIn("invites", state)
        self.assertEqual(got, [1, 2, 3])
        self.assertEqual(self.room(code).names[:4], ["Me", "Aunt", "Dad", "Sis"])

    async def test_full_table_refuses_the_link_and_the_key_is_gone(self):
        host, hello, st = await self.create(seats=2)
        code, key = hello["code"], st["shareKey"]
        await self.claim(code, key, "Aunt")
        late, h, _ = await self.claim(code, key, "Late")
        self.assertEqual(h["t"], "error")
        self.assertIsNone(self.room(code).shareKey)

    async def test_personal_links_still_work_and_shrink_the_pool(self):
        host, hello, st = await self.create(seats=3)
        code = hello["code"]
        personal = st["invites"]["2"]
        _, h, _ = await self.claim(code, personal, "Dad")
        self.assertEqual(h["seat"], 2)
        _, h, _ = await self.claim(code, st["shareKey"], "Aunt")
        self.assertEqual(h["seat"], 1)

    async def test_host_can_replace_the_group_link(self):
        host, hello, st = await self.create(seats=3)
        code, old = hello["code"], st["shareKey"]
        await host.send(t="act", action={"type": "knock"})   # any state refresh
        await host.send(t="reissue", seat="share")
        new = (await self._shared(host, lambda s: s.get("shareKey") not in (None, old)))
        _, h, _ = await self.claim(code, old, "Old")
        self.assertEqual(h["t"], "error")
        _, h, _ = await self.claim(code, new, "New")
        self.assertEqual(h["t"], "hello")

    async def _shared(self, bot, cond):
        for _ in range(20):
            m = await bot.recv("state")
            if cond(m):
                return m["shareKey"]
        raise AssertionError("no new key")

    async def test_group_link_survives_a_restart(self):
        host, hello, st = await self.create(seats=3)
        code, key = hello["code"], st["shareKey"]
        await self.stop()
        await self.boot()
        _, h, _ = await self.claim(code, key, "Aunt")
        self.assertEqual(h["t"], "hello")

    async def test_wrong_keys_still_count_against_the_guess_limit(self):
        host, hello, st = await self.create(seats=3)
        for _ in range(12):
            b, h, _ = await self.claim(hello["code"], "nope", "X")
            await b.ws.close()
        self.assertEqual(h["t"], "error")
        b, h, _ = await self.claim(hello["code"], st["shareKey"], "Aunt")
        self.assertEqual(h["t"], "error")        # the guesser is now locked out for a minute


if __name__ == "__main__":
    unittest.main()
