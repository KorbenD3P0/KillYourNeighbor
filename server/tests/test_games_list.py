"""The "My games" lookup: a person's saved {code, token} pairs come back as short summaries."""
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from test_server import Base


class GamesList(Base):
    async def ask(self, bot, games):
        await bot.send(t="games", games=games)
        return (await bot.recv("games", "error"))

    async def test_a_live_game_is_summarised_for_the_seat_that_asks(self):
        a, h = await self.host(name="Ann", cpus=1)
        b, hb = await self.guest(h["code"], "Bo")
        await a.send(t="start")
        await a.recv("state")
        lookup = await self.bot()                       # a second phone, not in any room
        msg = await self.ask(lookup, [{"code": h["code"], "token": hb["token"]}])
        (g,) = msg["games"]
        self.assertEqual((g["code"], g["stage"], g["seat"], g["host"]), (h["code"], "round", 1, False))
        self.assertEqual(g["names"], ["Ann", "Bo", "CPU 1"])
        self.assertIn(g["yourTurn"], (True, False))
        self.assertEqual(g["yourTurn"], self.app["rooms"][h["code"]].game.turn == 1)
        self.assertNotIn("hand", str(g))
        self.assertNotIn(hb["token"], str(msg))         # tokens are never echoed back

    async def test_the_lobby_is_listed_before_the_game_starts(self):
        a, h = await self.host(name="Ann")
        lookup = await self.bot()
        (g,) = (await self.ask(lookup, [{"code": h["code"], "token": h["token"]}]))["games"]
        self.assertEqual((g["stage"], g["seat"], g["host"], g["yourTurn"]), ("lobby", None, True, False))

    async def test_wrong_token_and_unknown_code_are_both_just_gone(self):
        a, h = await self.host(name="Ann")
        lookup = await self.bot()
        msg = await self.ask(lookup, [{"code": h["code"], "token": "nope"}, {"code": "ZZZZ", "token": "x"},
                                      {"code": h["code"].lower(), "token": h["token"]}])
        self.assertEqual([bool(g.get("gone")) for g in msg["games"]], [True, True, False])
        self.assertEqual(msg["games"][0], {"code": h["code"], "gone": True})   # a miss reveals nothing about the room

    async def test_it_works_from_inside_a_room_too(self):
        a, h = await self.host(name="Ann")
        msg = await self.ask(a, [{"code": h["code"], "token": h["token"]}])
        self.assertFalse(msg["games"][0].get("gone"))

    async def test_bad_requests_are_refused(self):
        lookup = await self.bot()
        for bad in ("x", None, [1], [{"token": "t"}], [{"code": "ABCD", "token": "t"}] * 21):
            msg = await self.ask(lookup, bad)
            self.assertEqual(msg["t"], "error", bad)

    async def test_a_miss_does_not_use_up_the_join_guess_budget(self):
        lookup = await self.bot()
        await self.ask(lookup, [{"code": "ZZZZ", "token": "x"}] * 20)
        await self.ask(lookup, [{"code": "ZZZZ", "token": "x"}] * 20)
        a, h = await self.host(name="Ann")
        g, _ = await self.guest(h["code"], "Bo")        # still allowed to join normally
        self.assertTrue(g)


if __name__ == "__main__":
    unittest.main()
