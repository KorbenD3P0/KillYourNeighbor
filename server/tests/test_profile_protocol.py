"""Profiles over the wire: make one, open it, bind it to a seat, and see a finished match in its history."""
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from test_results import play_match
from test_server import Base
from test_slow import SlowBase


class ProfileProtocol(Base):
    async def ask(self, bot, **msg):
        await bot.send(**msg)
        return await bot.recv("profile", "profile_deleted", "bound", "error")

    async def make(self, bot, name="Ann"):
        m = await self.ask(bot, t="profile_new", name=name)
        self.assertEqual(m["t"], "profile", m)
        return m

    async def test_a_new_profile_comes_with_its_secret_once(self):
        b = await self.bot()
        m = await self.make(b)
        self.assertEqual((m["name"], m["stats"]["games"], m["history"]), ("Ann", 0, []))
        self.assertEqual(len(m["achievements"]), 10)
        self.assertFalse(any(a["done"] for a in m["achievements"]))
        self.assertEqual(len(m["id"]), 8)
        again = await self.ask(b, t="profile_get", id=m["id"], secret=m["secret"])
        self.assertEqual(again["t"], "profile")
        self.assertNotIn("secret", again)               # never sent back after creation
        self.assertNotIn(m["secret"], str(again))

    async def test_wrong_secret_and_bad_input_are_refused(self):
        b = await self.bot()
        m = await self.make(b)
        for bad in (dict(id=m["id"], secret="nope"), dict(id="ZZZZZZZZ", secret=m["secret"]), dict(id=1, secret=2), dict()):
            r = await self.ask(b, t="profile_get", **bad)
            self.assertEqual(r["t"], "error", bad)
        r = await self.ask(b, t="profile_new", name="  ")
        self.assertEqual(r["t"], "error")

    async def test_guessing_secrets_is_rate_limited(self):
        b = await self.bot()
        m = await self.make(b)
        last = None
        for _ in range(12):
            last = await self.ask(b, t="profile_get", id=m["id"], secret="x")
        self.assertIn("Too many", last["msg"])
        ok = await self.ask(b, t="profile_get", id=m["id"], secret=m["secret"])      # even the right secret waits out the minute
        self.assertEqual(ok["t"], "error")

    async def test_making_profiles_is_limited_per_address(self):
        b = await self.bot()
        for _ in range(10):
            await self.make(b)
        r = await self.ask(b, t="profile_new", name="Eleven")
        self.assertEqual(r["t"], "error")

    async def test_rename_and_delete(self):
        b = await self.bot()
        m = await self.make(b)
        r = await self.ask(b, t="profile_rename", id=m["id"], secret=m["secret"], name="Anna")
        self.assertEqual((r["t"], r["name"]), ("profile", "Anna"))
        r = await self.ask(b, t="profile_rename", id=m["id"], secret="bad", name="X")
        self.assertEqual(r["t"], "error")
        r = await self.ask(b, t="profile_delete", id=m["id"], secret=m["secret"])
        self.assertEqual(r["t"], "profile_deleted")
        r = await self.ask(b, t="profile_get", id=m["id"], secret=m["secret"])
        self.assertEqual(r["t"], "error")

    async def test_bind_attaches_the_profile_to_the_seat(self):
        a, h = await self.host(name="Ann", cpus=1)
        m = await self.make(await self.bot())
        r = await self.ask(a, t="bind", id=m["id"], secret=m["secret"])
        self.assertEqual((r["t"], r["id"], r["name"]), ("bound", m["id"], "Ann"))
        self.assertEqual(self.app["rooms"][h["code"]].players[0].profile, m["id"])

    async def test_bind_with_a_wrong_secret_changes_nothing(self):
        a, h = await self.host(name="Ann", cpus=1)
        m = await self.make(await self.bot())
        r = await self.ask(a, t="bind", id=m["id"], secret="wrong")
        self.assertEqual(r["t"], "error")
        self.assertIsNone(self.app["rooms"][h["code"]].players[0].profile)

    async def test_nobody_else_can_use_my_profile_at_the_same_table(self):
        a, h = await self.host(name="Ann")
        b, _ = await self.guest(h["code"], "Bo")
        m = await self.make(await self.bot())
        self.assertEqual((await self.ask(a, t="bind", id=m["id"], secret=m["secret"]))["t"], "bound")
        self.assertEqual((await self.ask(b, t="bind", id=m["id"], secret=m["secret"]))["t"], "error")

    async def test_a_finished_match_shows_up_in_the_history_and_stats(self):
        a, h = await self.host(name="Ann", cpus=2, losingScore=50)
        m = await self.make(await self.bot())
        await self.ask(a, t="bind", id=m["id"], secret=m["secret"])
        await a.send(t="start")
        await a.recv("state")
        final = await play_match(a)
        reader = await self.bot()
        got = await self.ask(reader, t="profile_get", id=m["id"], secret=m["secret"])
        self.assertEqual(got["stats"]["games"], 1)
        won = 0 in final["matchWinners"]
        self.assertEqual(got["stats"]["won"], int(won))
        (g,) = got["history"]
        self.assertEqual((g["code"], g["won"], g["total"], g["roundWins"]), (h["code"], won, final["totals"][0], final["wins"][0]))
        done = {a["id"] for a in got["achievements"] if a["done"]}
        self.assertIn("first_match", done)
        self.assertEqual("first_win" in done, won)
        self.assertEqual([o["name"] for o in g["others"]], ["CPU 1", "CPU 2"])
        self.assertTrue(all(o["cpu"] for o in g["others"]))

    async def test_a_guest_only_match_leaves_no_trace(self):
        a, h = await self.host(name="Ann", cpus=2, losingScore=50)
        await a.send(t="start")
        await a.recv("state")
        await play_match(a)
        self.assertEqual(self.app["profiles"].db.execute("SELECT COUNT(*) FROM games").fetchone()[0], 0)

    async def test_history_pages_with_limit_and_before(self):
        m = await self.make(await self.bot())
        profiles = self.app["profiles"]
        for i in range(5):
            profiles.record({"code": "G%d" % i, "mode": "live", "rounds": 3, "losingScore": 300, "decks": 1, "seats": [
                {"seat": 0, "name": "Ann", "profile": m["id"], "cpu": False, "total": 10, "wins": 1, "won": True}]})
        r = await self.bot()
        first = await self.ask(r, t="profile_get", id=m["id"], secret=m["secret"], limit=2)
        self.assertEqual([g["code"] for g in first["history"]], ["G4", "G3"])
        more = await self.ask(r, t="profile_get", id=m["id"], secret=m["secret"], limit=10, before=first["history"][-1]["id"])
        self.assertEqual([g["code"] for g in more["history"]], ["G2", "G1", "G0"])
        bad = await self.ask(r, t="profile_get", id=m["id"], secret=m["secret"], limit="lots")
        self.assertEqual(bad["t"], "error")

    async def test_profiles_work_from_inside_a_room_too(self):
        a, h = await self.host(name="Ann")
        m = await self.make(a)
        self.assertEqual(m["t"], "profile")


class Saved(SlowBase):
    async def test_profiles_survive_a_restart_and_the_file_is_private(self):
        b = await self.bot()
        await b.send(t="profile_new", name="Ann")
        m = await b.recv("profile", "error")
        await self.stop()
        await self.boot()
        b2 = await self.bot()
        await b2.send(t="profile_get", id=m["id"], secret=m["secret"])
        self.assertEqual((await b2.recv("profile", "error"))["name"], "Ann")
        path = os.path.join(self.tmp, "profiles.db")
        self.assertEqual(oct(os.stat(path).st_mode & 0o777), "0o600")
        self.assertNotIn(m["secret"].encode(), open(path, "rb").read())      # only its hash is on disk


if __name__ == "__main__":
    unittest.main()
