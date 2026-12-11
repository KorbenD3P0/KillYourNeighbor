"""Achievements: worked out from a profile's finished matches."""
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from achievements import ACHIEVEMENTS, compute
from profiles import Profiles
from test_profiles import match, seat


def m(ended=1.0, won=False, wins=1, rounds=4, mode="live", players=3, people=1):
    return {"ended": ended, "mode": mode, "rounds": rounds, "won": won, "wins": wins, "players": players, "people": people}


def by_id(matches):
    return {a["id"]: a for a in compute(matches)}


class Rules(unittest.TestCase):
    def test_nothing_is_earned_without_matches_and_every_one_is_listed_in_order(self):
        out = compute([])
        self.assertEqual([a["id"] for a in out], [a[0] for a in ACHIEVEMENTS])
        self.assertTrue(all(not a["done"] and a["progress"] == 0 and a["earned"] is None for a in out))

    def test_first_match_and_first_win_carry_the_time_they_were_earned(self):
        a = by_id([m(ended=10, won=False), m(ended=20, won=True), m(ended=30, won=True)])
        self.assertEqual((a["first_match"]["done"], a["first_match"]["earned"]), (True, 10))
        self.assertEqual((a["first_win"]["done"], a["first_win"]["earned"]), (True, 20))

    def test_counts_show_progress_and_stop_at_the_goal(self):
        a = by_id([m(won=True)] * 4)
        self.assertEqual((a["wins_10"]["progress"], a["wins_10"]["done"]), (4, False))
        b = by_id([m(ended=float(i), won=True) for i in range(1, 31)])
        self.assertEqual((b["wins_10"]["progress"], b["wins_10"]["earned"]), (10, 10.0))
        self.assertEqual((b["matches_25"]["progress"], b["matches_25"]["earned"]), (25, 25.0))

    def test_a_win_streak_needs_wins_in_a_row_and_stays_earned_after_a_loss(self):
        self.assertFalse(by_id([m(won=True), m(won=True), m(won=False), m(won=True)])["streak_3"]["done"])
        a = by_id([m(won=True), m(won=True), m(ended=9.0, won=True), m(won=False)])
        self.assertEqual((a["streak_3"]["done"], a["streak_3"]["earned"], a["streak_3"]["progress"]), (True, 9.0, 3))

    def test_clean_sweep_needs_every_round_and_at_least_two(self):
        self.assertTrue(by_id([m(won=True, wins=4, rounds=4)])["sweep"]["done"])
        self.assertFalse(by_id([m(won=True, wins=3, rounds=4)])["sweep"]["done"])
        self.assertFalse(by_id([m(won=True, wins=1, rounds=1)])["sweep"]["done"])
        self.assertFalse(by_id([m(won=False, wins=4, rounds=4)])["sweep"]["done"])

    def test_rounds_won_add_up_across_matches(self):
        a = by_id([m(wins=10), m(wins=10), m(ended=3.0, wins=10)])
        self.assertEqual((a["rounds_25"]["done"], a["rounds_25"]["earned"]), (True, 3.0))

    def test_table_size_and_company(self):
        self.assertFalse(by_id([m(players=3)])["full_table"]["done"])
        self.assertTrue(by_id([m(players=4)])["full_table"]["done"])
        self.assertFalse(by_id([m(people=2)])["friends"]["done"])      # one other person is not enough
        self.assertTrue(by_id([m(people=3)])["friends"]["done"])

    def test_the_slow_win_must_be_a_win_in_a_slow_game(self):
        self.assertFalse(by_id([m(mode="slow", won=False)])["slow_win"]["done"])
        self.assertFalse(by_id([m(mode="live", won=True)])["slow_win"]["done"])
        self.assertTrue(by_id([m(mode="slow", won=True)])["slow_win"]["done"])


class FromTheStore(unittest.TestCase):
    def setUp(self):
        self.t = 1000.0
        self.p = Profiles(":memory:", now=lambda: self.t)
        self.a, self.b = self.p.create("Ann"), self.p.create("Bo")

    def play(self, code, a_won, **kw):
        self.t += 10
        return self.p.record(match(code, [
            seat(0, "Ann", self.a["id"], total=90, wins=4 if a_won else 0, won=a_won),
            seat(1, "Bo", self.b["id"], total=310, wins=0 if a_won else 4, won=not a_won),
            seat(2, "CPU 1", None, cpu=True, total=200),
            seat(3, "CPU 2", None, cpu=True, total=250)], **kw))

    def test_a_new_profile_has_none(self):
        out = self.p.achievements(self.a["id"])
        self.assertEqual(len(out), len(ACHIEVEMENTS))
        self.assertFalse(any(a["done"] for a in out))

    def test_results_in_the_store_earn_them_for_each_person_separately(self):
        self.play("AAAA", True)
        got = {a["id"]: a for a in self.p.achievements(self.a["id"])}
        self.assertTrue(got["first_win"]["done"] and got["sweep"]["done"] and got["full_table"]["done"])
        self.assertFalse(got["friends"]["done"])       # Ann and Bo are two people, so only one other
        theirs = {a["id"]: a for a in self.p.achievements(self.b["id"])}
        self.assertTrue(theirs["first_match"]["done"])
        self.assertFalse(theirs["first_win"]["done"])

    def test_a_slow_game_win_is_recognised(self):
        self.play("SSSS", True, mode="slow")
        self.assertTrue({a["id"]: a for a in self.p.achievements(self.a["id"])}["slow_win"]["done"])

    def test_deleting_the_profile_leaves_no_trace_of_it_for_others(self):
        self.play("AAAA", True)
        secret = self.a["secret"]
        self.p.delete(self.a["id"], secret)
        self.assertTrue({a["id"]: a for a in self.p.achievements(self.b["id"])}["first_match"]["done"])


if __name__ == "__main__":
    unittest.main()
