"""A finished match is reported once, with each seat's result and the profile of whoever held it."""
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from rooms import RoomError
from test_server import Base, autoplay
from test_slow import SlowBase


async def play_match(bot, rounds=40):
    """One person against CPUs: keep playing rounds until the match is over."""
    for _ in range(rounds):
        m = await autoplay(bot)
        if m["stage"] == "match_over":
            return m
        await bot.send(t="next")
        await bot.recv("state")
    raise AssertionError("the match never ended")


class Results(Base):
    async def test_a_finished_match_is_reported_once_with_the_profile_on_the_human_seat(self):
        a, h = await self.host(name="Ann", cpus=2, losingScore=50)
        room = self.app["rooms"][h["code"]]
        got = []
        room.on_result = got.append
        await room.bind_profile(room.players[0], "ANNPROF1")
        await a.send(t="start")
        await a.recv("state")
        final = await play_match(a)
        self.assertEqual(len(got), 1)
        rec = got[0]
        self.assertEqual((rec["code"], rec["mode"], rec["losingScore"], rec["decks"]), (h["code"], "live", 50, 1))
        self.assertEqual([s["seat"] for s in rec["seats"]], [0, 1, 2])
        self.assertEqual([s["name"] for s in rec["seats"]], final["names"])
        self.assertEqual([s["profile"] for s in rec["seats"]], ["ANNPROF1", None, None])
        self.assertEqual([s["cpu"] for s in rec["seats"]], [False, True, True])
        self.assertEqual([s["total"] for s in rec["seats"]], final["totals"])
        self.assertEqual([s["wins"] for s in rec["seats"]], final["wins"])
        self.assertEqual([s["seat"] for s in rec["seats"] if s["won"]], final["matchWinners"])
        self.assertEqual(rec["rounds"], final["round"])

    async def test_a_guest_has_no_profile_in_the_record(self):
        a, h = await self.host(name="Ann", cpus=2, losingScore=50)
        room = self.app["rooms"][h["code"]]
        got = []
        room.on_result = got.append
        await a.send(t="start")
        await a.recv("state")
        await play_match(a)
        self.assertEqual([s["profile"] for s in got[0]["seats"]], [None, None, None])

    async def test_a_failing_recorder_does_not_break_the_game(self):
        a, h = await self.host(name="Ann", cpus=2, losingScore=50)
        room = self.app["rooms"][h["code"]]

        def boom(_):
            raise RuntimeError("disk full")
        room.on_result = boom
        await a.send(t="start")
        await a.recv("state")
        final = await play_match(a)
        self.assertEqual(final["stage"], "match_over")

    async def test_a_profile_cannot_sit_twice_at_one_table(self):
        a, h = await self.host(name="Ann")
        b, _ = await self.guest(h["code"], "Bo")
        room = self.app["rooms"][h["code"]]
        await room.bind_profile(room.players[0], "SAMEPROF")
        with self.assertRaises(RoomError):
            await room.bind_profile(room.players[1], "SAMEPROF")
        await room.bind_profile(room.players[0], "SAMEPROF")          # the same person again is fine


class SavedGames(SlowBase):
    async def test_the_profile_survives_a_server_restart(self):
        a, hello, st = await self.create("Ann", seats=2, cpus=0)
        room = self.app["rooms"][hello["code"]]
        await room.bind_profile(room.players[0], "ANNPROF1")
        room._persist()
        await self.stop()
        await self.boot()
        again = self.app["rooms"][hello["code"]]
        self.assertEqual(again.players[0].profile, "ANNPROF1")

    async def test_the_match_id_survives_a_server_restart_and_changes_on_a_rematch(self):
        a, hello, st = await self.create("Ann", seats=1, cpus=2)
        room = self.app["rooms"][hello["code"]]
        first = room.matchId
        self.assertTrue(first)
        room._persist()
        await self.stop()
        await self.boot()
        again = self.app["rooms"][hello["code"]]
        self.assertEqual(again.matchId, first)
        again.stage = "match_over"
        again.mode = "slow"
        await again.rematch(again.players[0])
        self.assertNotEqual(again.matchId, first)
        self.assertEqual(again.roundNo, 1)


class RoundResults(Base):
    async def test_every_finished_round_is_reported_before_the_match_result(self):
        a, h = await self.host(name="Ann", cpus=2, losingScore=50)
        room = self.app["rooms"][h["code"]]
        order = []
        rounds = []
        room.on_round = lambda rec: (rounds.append(rec), order.append("round"))
        room.on_result = lambda rec: order.append("match")
        await room.bind_profile(room.players[0], "ANNPROF1")
        await a.send(t="start")
        await a.recv("state")
        final = await play_match(a)
        self.assertEqual(len(rounds), final["round"])
        self.assertEqual([r["round"] for r in rounds], list(range(1, final["round"] + 1)))
        self.assertEqual(order, ["round"] * final["round"] + ["match"])         # the last round comes first, then the match
        self.assertEqual(len({r["match"] for r in rounds}), 1)
        for r in rounds:
            self.assertEqual([s["profile"] for s in r["seats"]], ["ANNPROF1", None, None])
            self.assertEqual(sum(1 for s in r["seats"] if s["won"]), 1)
            self.assertTrue(all(s["points"] >= 0 for s in r["seats"]))
        self.assertEqual([sum(r["seats"][i]["won"] for r in rounds) for i in range(3)], final["wins"])
        self.assertEqual([sum(r["seats"][i]["points"] for r in rounds) for i in range(3)], final["totals"])

    async def test_a_failing_round_recorder_does_not_break_the_game(self):
        a, h = await self.host(name="Ann", cpus=2, losingScore=50)
        room = self.app["rooms"][h["code"]]

        def boom(_):
            raise RuntimeError("disk full")
        room.on_round = boom
        await a.send(t="start")
        await a.recv("state")
        self.assertEqual((await play_match(a))["stage"], "match_over")

    async def test_the_real_store_gets_the_rounds(self):
        a, h = await self.host(name="Ann", cpus=2, losingScore=50)
        room = self.app["rooms"][h["code"]]
        store = self.app["profiles"]
        ann = store.create("Ann")
        await room.bind_profile(room.players[0], ann["id"])
        await a.send(t="start")
        await a.recv("state")
        final = await play_match(a)
        s = store.stats(ann["id"])
        self.assertEqual(s["roundsPlayed"], final["round"])
        self.assertEqual((s["roundsWon"], s["games"]), (final["wins"][0], 1))


if __name__ == "__main__":
    unittest.main()
