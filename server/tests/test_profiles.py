"""The profile store on its own: secrets, results, stats, history and deletion."""
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from profiles import Profiles, ProfileError, ID_ALPHABET


def seat(seat, name, profile=None, cpu=False, total=0, wins=0, won=False):
    return {"seat": seat, "name": name, "profile": profile, "cpu": cpu, "total": total, "wins": wins, "won": won}


def match(code, seats, **kw):
    return {"code": code, "mode": "live", "rounds": 4, "losingScore": 300, "decks": 1, "seats": seats, **kw}


class Store(unittest.TestCase):
    def setUp(self):
        self.t = 1000.0
        self.p = Profiles(":memory:", now=lambda: self.t)

    def test_create_gives_an_id_and_a_secret_that_open_it(self):
        a = self.p.create("  Ann   Lee ")
        self.assertEqual(a["name"], "Ann Lee")
        self.assertEqual(len(a["id"]), 8)
        self.assertTrue(set(a["id"]) <= set(ID_ALPHABET))
        self.assertEqual(self.p.check(a["id"], a["secret"]), "Ann Lee")

    def test_the_secret_is_stored_only_as_a_hash(self):
        a = self.p.create("Ann")
        dump = str(self.p.db.execute("SELECT * FROM profiles").fetchall())
        self.assertNotIn(a["secret"], dump)

    def test_wrong_secret_unknown_id_and_junk_are_refused_alike(self):
        a = self.p.create("Ann")
        for pid, sec in ((a["id"], "nope"), ("ZZZZZZZZ", a["secret"]), (None, None), (5, 5), (a["id"], "")):
            self.assertIsNone(self.p.check(pid, sec))
        with self.assertRaises(ProfileError):
            self.p.require(a["id"], "nope")

    def test_names_are_cleaned_and_required(self):
        self.assertEqual(self.p.create("A" * 40)["name"], "A" * 16)
        self.assertEqual(self.p.create("Bo\x00\x07b")["name"], "Bob")
        for bad in ("", "   ", "\x00\x01", None, 7):
            with self.assertRaises(ProfileError):
                self.p.create(bad)

    def test_ids_are_unique(self):
        ids = {self.p.create("P")["id"] for _ in range(200)}
        self.assertEqual(len(ids), 200)

    def test_rename_needs_the_secret(self):
        a = self.p.create("Ann")
        self.assertEqual(self.p.rename(a["id"], a["secret"], "Anna"), "Anna")
        self.assertEqual(self.p.check(a["id"], a["secret"]), "Anna")
        with self.assertRaises(ProfileError):
            self.p.rename(a["id"], "wrong", "Hacked")
        with self.assertRaises(ProfileError):
            self.p.rename(a["id"], a["secret"], "  ")


class Results(unittest.TestCase):
    def setUp(self):
        self.t = 1000.0
        self.p = Profiles(":memory:", now=lambda: self.t)
        self.a, self.b = self.p.create("Ann"), self.p.create("Bo")

    def play(self, code, a_won, a_total=120, b_total=310):
        self.t += 10
        a, b = self.a["id"], self.b["id"]
        return self.p.record(match(code, [
            seat(0, "Ann", a, total=a_total, wins=3 if a_won else 1, won=a_won),
            seat(1, "Bo", b, total=b_total, wins=1 if a_won else 3, won=not a_won),
            seat(2, "CPU 1", None, cpu=True, total=200)]))

    def test_games_without_a_profile_are_not_kept(self):
        self.assertIsNone(self.p.record(match("ABCD", [seat(0, "Guest"), seat(1, "CPU 1", cpu=True)])))
        self.assertEqual(self.p.db.execute("SELECT COUNT(*) FROM games").fetchone()[0], 0)

    def test_stats_count_games_wins_and_rounds(self):
        self.play("AAAA", True, a_total=90)
        self.play("BBBB", False)
        self.play("CCCC", True, a_total=150)
        s = self.p.stats(self.a["id"])
        self.assertEqual((s["games"], s["won"], s["lost"], s["roundsWon"], s["bestWinningScore"]), (3, 2, 1, 7, 90))
        self.assertEqual(self.p.stats(self.b["id"])["won"], 1)

    def test_stats_for_a_new_profile_are_zero(self):
        s = self.p.stats(self.a["id"])
        self.assertEqual((s["games"], s["won"], s["roundsWon"], s["bestWinningScore"]), (0, 0, 0, None))

    def test_history_is_newest_first_with_the_others_and_pages_backwards(self):
        for i in range(5):
            self.play("G%03d" % i, i % 2 == 0)
        h = self.p.history(self.a["id"], limit=2)
        self.assertEqual([g["code"] for g in h], ["G004", "G003"])
        self.assertEqual([o["name"] for o in h[0]["others"]], ["Bo", "CPU 1"])
        self.assertTrue(h[0]["won"])
        self.assertFalse(h[1]["won"])
        older = self.p.history(self.a["id"], limit=10, before=h[-1]["id"])
        self.assertEqual([g["code"] for g in older], ["G002", "G001", "G000"])

    def test_history_limit_is_capped(self):
        self.assertEqual(self.p.history(self.a["id"], limit=10 ** 6), [])
        self.assertEqual(self.p.history(self.a["id"], limit=-5), [])

    def test_one_person_never_sees_anothers_history(self):
        self.play("AAAA", True)
        c = self.p.create("Cy")
        self.assertEqual(self.p.history(c["id"]), [])
        self.assertEqual(self.p.stats(c["id"])["games"], 0)

    def test_delete_removes_the_profile_and_its_name_from_games(self):
        self.play("AAAA", True)
        self.p.delete(self.a["id"], self.a["secret"])
        self.assertIsNone(self.p.check(self.a["id"], self.a["secret"]))
        names = [r[0] for r in self.p.db.execute("SELECT name FROM game_players ORDER BY seat")]
        self.assertEqual(names, ["Player", "Bo", "CPU 1"])
        # Bo's own history survives, with Ann shown anonymously
        (g,) = self.p.history(self.b["id"])
        self.assertEqual(g["others"][0]["name"], "Player")

    def test_delete_needs_the_secret(self):
        with self.assertRaises(ProfileError):
            self.p.delete(self.a["id"], "wrong")
        self.assertIsNotNone(self.p.check(self.a["id"], self.a["secret"]))

    def test_a_deleted_id_cannot_be_reused_to_read_old_history(self):
        self.play("AAAA", True)
        self.p.delete(self.a["id"], self.a["secret"])
        self.assertEqual(self.p.history(self.a["id"]), [])


if __name__ == "__main__":
    unittest.main()
