"""Circles on their own: joining, leaving, ownership, and the leaderboard rules."""
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from circles import Circles, CIRCLES_PER_PROFILE, MEMBER_MAX
from profiles import Profiles, ProfileError
from test_profiles import match, seat


class CircleStore(unittest.TestCase):
    def setUp(self):
        self.t = 1000.0
        self.p = Profiles(":memory:", now=self.clock)
        self.c = Circles(self.p)
        self.ann, self.bo, self.cy = (self.p.create(n)["id"] for n in ("Ann", "Bo", "Cy"))

    def clock(self):
        self.t += 1
        return self.t

    def circle(self, owner=None, *others):
        cid = self.c.create(owner or self.ann, "House")
        code = self.c.mine(owner or self.ann)[0]["code"]
        for o in others:
            self.c.join(o, code)
        return cid, code

    def play(self, *results, code="G"):
        """results: (profile, total, won) per seat; a profile of None is a CPU."""
        seats = [seat(i, (self.name(p) if p else f"CPU {i}"), p, cpu=p is None, total=t, wins=1 if w else 0, won=w)
                 for i, (p, t, w) in enumerate(results)]
        self.p.record(match(code, seats))

    def name(self, pid):
        return self.p.db.execute("SELECT name FROM profiles WHERE id = ?", (pid,)).fetchone()[0]

    # ------------------------------------------------------------ making and joining

    def test_create_makes_the_creator_owner_and_member(self):
        cid, code = self.circle()
        self.assertEqual(len(code), 6)
        [mine] = self.c.mine(self.ann)
        self.assertEqual((mine["id"], mine["name"], mine["owner"], mine["members"]), (cid, "House", True, 1))

    def test_names_are_tidied_and_required(self):
        self.c.create(self.ann, "  The   Lees ")
        self.assertEqual(self.c.mine(self.ann)[0]["name"], "The Lees")
        for bad in ("", "   ", None, 5):
            with self.assertRaises(ProfileError):
                self.c.create(self.ann, bad)

    def test_joining_by_code_ignores_case_and_spaces(self):
        cid, code = self.circle()
        self.assertEqual(self.c.join(self.bo, " " + code.lower() + " "), cid)
        self.assertEqual(self.c.mine(self.bo)[0]["owner"], False)
        self.assertEqual(self.c.mine(self.ann)[0]["members"], 2)

    def test_joining_twice_changes_nothing_and_a_wrong_code_is_refused(self):
        cid, code = self.circle()
        self.c.join(self.bo, code)
        self.c.join(self.bo, code)
        self.assertEqual(self.c.mine(self.ann)[0]["members"], 2)
        for bad in ("ZZZZZZ", "", None, 7):
            with self.assertRaises(ProfileError):
                self.c.join(self.bo, bad)

    def test_a_circle_holds_at_most_thirty(self):
        cid, code = self.circle()
        for i in range(MEMBER_MAX - 1):
            self.c.join(self.p.create(f"P{i}")["id"], code)
        with self.assertRaises(ProfileError):
            self.c.join(self.bo, code)

    def test_a_profile_is_in_at_most_ten_circles(self):
        for i in range(CIRCLES_PER_PROFILE):
            self.c.create(self.ann, f"C{i}")
        with self.assertRaises(ProfileError):
            self.c.create(self.ann, "One too many")
        other = self.c.create(self.bo, "Bo's")
        with self.assertRaises(ProfileError):
            self.c.join(self.ann, self.c.mine(self.bo)[0]["code"])

    # ------------------------------------------------------------ leaving, owning, removing

    def test_leaving_removes_you_and_a_stranger_cannot_read_or_leave(self):
        cid, code = self.circle(self.ann, self.bo)
        self.c.leave(self.bo, cid)
        self.assertEqual(self.c.mine(self.bo), [])
        for fn in (lambda: self.c.board(self.cy, cid), lambda: self.c.leave(self.cy, cid), lambda: self.c.board(self.bo, cid)):
            with self.assertRaises(ProfileError):
                fn()

    def test_the_owner_leaving_hands_over_to_the_longest_standing_member(self):
        cid, code = self.circle(self.ann, self.bo, self.cy)
        self.c.leave(self.ann, cid)
        self.assertTrue(self.c.mine(self.bo)[0]["owner"])
        self.assertFalse(self.c.mine(self.cy)[0]["owner"])

    def test_the_last_one_out_deletes_the_circle(self):
        cid, code = self.circle()
        self.c.leave(self.ann, cid)
        with self.assertRaises(ProfileError):
            self.c.join(self.bo, code)
        self.assertEqual(self.p.db.execute("SELECT COUNT(*) FROM circles").fetchone()[0], 0)

    def test_only_the_owner_removes_or_renames(self):
        cid, code = self.circle(self.ann, self.bo, self.cy)
        for fn in (lambda: self.c.remove(self.bo, cid, self.cy), lambda: self.c.rename(self.bo, cid, "Mine now")):
            with self.assertRaises(ProfileError):
                fn()
        self.c.remove(self.ann, cid, self.cy)
        self.assertEqual(self.c.mine(self.cy), [])
        self.c.rename(self.ann, cid, "Renamed")
        self.assertEqual(self.c.mine(self.ann)[0]["name"], "Renamed")
        with self.assertRaises(ProfileError):
            self.c.remove(self.ann, cid, self.cy)             # already gone
        with self.assertRaises(ProfileError):
            self.c.remove(self.ann, cid, self.ann)            # the owner leaves instead

    def test_deleting_a_profile_takes_it_out_of_its_circles(self):
        a = self.p.create("Dee")
        cid = self.c.create(a["id"], "Dee's")
        self.c.join(self.bo, self.c.mine(a["id"])[0]["code"])
        self.p.delete(a["id"], a["secret"])
        self.assertEqual([m["name"] for m in self.c.board(self.bo, cid)["board"]], ["Bo"])
        self.assertTrue(self.c.mine(self.bo)[0]["owner"])

    # ------------------------------------------------------------ the leaderboard

    def test_a_new_circle_lists_everyone_with_zeros(self):
        cid, code = self.circle(self.ann, self.bo)
        b = self.c.board(self.ann, cid)
        self.assertEqual([(r["name"], r["games"], r["won"], r["rank"]) for r in b["board"]], [("Ann", 0, 0, 1), ("Bo", 0, 0, 1)])
        self.assertEqual((b["name"], b["code"], b["owner"]), ("House", code, True))

    def test_only_matches_between_two_or_more_members_count(self):
        cid, code = self.circle(self.ann, self.bo)
        self.play((self.ann, 40, True), (None, 90, False), code="SOLO")              # Ann alone against a CPU: not counted
        self.play((self.ann, 60, False), (self.bo, 30, True), (None, 70, False), code="BOTH")
        self.play((self.ann, 10, True), (self.cy, 99, False), code="OUTSIDER")       # Cy is not in the circle: only one member
        rows = {r["name"]: r for r in self.c.board(self.ann, cid)["board"]}
        self.assertEqual((rows["Ann"]["games"], rows["Ann"]["won"], rows["Ann"]["lost"]), (1, 0, 1))
        self.assertEqual((rows["Bo"]["games"], rows["Bo"]["won"], rows["Bo"]["bestWinningScore"]), (1, 1, 30))

    def test_ranking_by_wins_then_fewer_games_with_shared_ranks_for_ties(self):
        cid, code = self.circle(self.ann, self.bo, self.cy)
        self.play((self.ann, 20, True), (self.bo, 50, False), code="1")
        self.play((self.ann, 20, True), (self.cy, 50, False), code="2")
        self.play((self.bo, 20, True), (self.cy, 50, False), code="3")
        rows = self.c.board(self.cy, cid)["board"]
        self.assertEqual([(r["name"], r["won"], r["games"], r["rank"]) for r in rows], [("Ann", 2, 2, 1), ("Bo", 1, 2, 2), ("Cy", 0, 2, 3)])
        self.assertTrue(rows[2]["you"] and not rows[0]["you"])
        self.assertTrue(rows[0]["owner"] and not rows[1]["owner"])

    def test_equal_records_share_a_rank(self):
        cid, code = self.circle(self.ann, self.bo)
        self.play((self.ann, 20, True), (self.bo, 20, True), code="X")
        self.assertEqual([r["rank"] for r in self.c.board(self.ann, cid)["board"]], [1, 1])

    def test_the_board_exposes_nothing_secret(self):
        cid, code = self.circle(self.ann, self.bo)
        self.play((self.ann, 1, True), (self.bo, 2, False))
        text = str(self.c.board(self.ann, cid)) + str(self.c.mine(self.ann))
        for secret in ("secret", "hash"):
            self.assertNotIn(secret, text)


class CircleRounds(unittest.TestCase):
    def setUp(self):
        self.t = 1000.0
        self.p = Profiles(":memory:", now=lambda: self.t)
        self.c = Circles(self.p)
        self.ann, self.bo, self.cy = (self.p.create(n)["id"] for n in ("Ann", "Bo", "Cy"))
        self.cid = self.c.create(self.ann, "House")
        code = self.c.mine(self.ann)[0]["code"]
        self.c.join(self.bo, code)

    def rows(self):
        return {r["name"]: r for r in self.c.board(self.ann, self.cid)["board"]}

    def test_the_board_moves_after_a_round_with_no_finished_match(self):
        self.p.record_round({"code": "T1", "match": "m", "round": 1, "mode": "live", "seats": [
            {"seat": 0, "name": "Ann", "profile": self.ann, "cpu": False, "points": 0, "won": True},
            {"seat": 1, "name": "Bo", "profile": self.bo, "cpu": False, "points": 9, "won": False}]})
        r = self.rows()
        self.assertEqual((r["Ann"]["roundsWon"], r["Bo"]["roundsWon"], r["Ann"]["games"]), (1, 0, 0))
        board = self.c.board(self.ann, self.cid)["board"]
        self.assertEqual([x["name"] for x in board], ["Ann", "Bo"])      # more rounds won ranks first even with no match wins
        self.assertEqual([x["rank"] for x in board], [1, 2])

    def test_a_round_played_alone_or_with_outsiders_does_not_count(self):
        self.p.record_round({"code": "T2", "match": "m", "round": 1, "mode": "live", "seats": [
            {"seat": 0, "name": "Ann", "profile": self.ann, "cpu": False, "points": 0, "won": True},
            {"seat": 1, "name": "Cy", "profile": self.cy, "cpu": False, "points": 9, "won": False}]})
        self.p.record_round({"code": "T3", "match": "m", "round": 1, "mode": "live", "seats": [
            {"seat": 0, "name": "Bo", "profile": self.bo, "cpu": False, "points": 0, "won": True},
            {"seat": 1, "name": "CPU 1", "profile": None, "cpu": True, "points": 9, "won": False}]})
        r = self.rows()
        self.assertEqual((r["Ann"]["roundsWon"], r["Bo"]["roundsWon"]), (0, 0))


if __name__ == "__main__":
    unittest.main()
