"""Transfer codes: the store on its own, then over the wire with a profile and a real seat."""
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from handoff import Handoffs, MAX_PENDING
from test_server import Base

REPLIES = ("handoff", "handoff_data", "profile", "error")


class Store(unittest.TestCase):
    def setUp(self):
        self.t = 0.0
        self.h = Handoffs(now=lambda: self.t, ttl=600)

    def test_a_code_works_once(self):
        code = self.h.create({"x": 1})
        self.assertEqual(len(code), 8)
        self.assertEqual(self.h.claim(code), {"x": 1})
        self.assertIsNone(self.h.claim(code))

    def test_case_spaces_and_dashes_are_ignored(self):
        code = self.h.create({"x": 1})
        self.assertEqual(self.h.claim(" " + code[:4].lower() + "-" + code[4:].lower() + " "), {"x": 1})

    def test_it_expires(self):
        code = self.h.create({"x": 1})
        self.t = 601
        self.assertIsNone(self.h.claim(code))
        self.assertEqual(self.h.pending, {})

    def test_junk_is_refused(self):
        for bad in (None, 5, "", "nope", ["a"]):
            self.assertIsNone(self.h.claim(bad))

    def test_there_is_a_cap_on_outstanding_codes(self):
        for _ in range(MAX_PENDING):
            self.assertIsNotNone(self.h.create({}))
        self.assertIsNone(self.h.create({}))
        self.t = 601                                        # once they expire there is room again
        self.assertIsNotNone(self.h.create({}))


class OverTheWire(Base):
    async def ask(self, bot, **msg):
        await bot.send(**msg)
        return await bot.recv(*REPLIES)

    async def person(self, name="Ann"):
        b = await self.bot()
        m = await self.ask(b, t="profile_new", name=name)
        return b, {"id": m["id"], "secret": m["secret"]}

    async def test_a_profile_and_a_seat_move_to_another_device(self):
        old, me = await self.person()
        host, hello = await self.host("Ann")
        made = await self.ask(old, t="handoff_new", games=[{"code": hello["code"], "token": hello["token"]}], **me)
        self.assertEqual((made["t"], made["profile"], made["games"], made["expires"]), ("handoff", True, 1, 600))
        new = await self.bot()
        got = await self.ask(new, t="handoff_claim", code=made["code"].lower())
        self.assertEqual(got["t"], "handoff_data")
        self.assertEqual(got["profile"], {"id": me["id"], "secret": me["secret"], "name": "Ann"})
        self.assertEqual(got["games"], [{"code": hello["code"], "token": hello["token"], "name": "Ann"}])
        again = await self.ask(await self.bot(), t="handoff_claim", code=made["code"])
        self.assertEqual(again["t"], "error")                                    # one use only
        # the transferred token really does open the seat on the new device
        n = await self.bot()
        await n.send(t="rejoin", code=hello["code"], token=got["games"][0]["token"])
        self.assertEqual((await n.recv("hello", "error"))["t"], "hello")

    async def test_games_only_and_profile_only_both_work(self):
        host, hello = await self.host("Ann")
        guest = await self.bot()
        made = await self.ask(guest, t="handoff_new", games=[{"code": hello["code"], "token": hello["token"]}])
        got = await self.ask(await self.bot(), t="handoff_claim", code=made["code"])
        self.assertEqual((got["profile"], len(got["games"])), (None, 1))
        old, me = await self.person()
        made = await self.ask(old, t="handoff_new", **me)
        got = await self.ask(await self.bot(), t="handoff_claim", code=made["code"])
        self.assertEqual((got["profile"]["id"], got["games"]), (me["id"], []))

    async def test_nothing_to_transfer_and_made_up_seats_are_refused(self):
        b = await self.bot()
        self.assertEqual((await self.ask(b, t="handoff_new"))["t"], "error")
        host, hello = await self.host("Ann")
        r = await self.ask(b, t="handoff_new", games=[{"code": hello["code"], "token": "forged"}, {"code": "NOPE", "token": "x"}])
        self.assertEqual(r["t"], "error")                              # neither seat is real, so nothing travels
        r = await self.ask(b, t="handoff_new", games=[{"code": hello["code"], "token": hello["token"]}, {"code": "NOPE", "token": "x"}])
        self.assertEqual((r["t"], r["games"]), ("handoff", 1))         # the real one still goes

    async def test_a_wrong_secret_gets_no_code(self):
        old, me = await self.person()
        r = await self.ask(old, t="handoff_new", id=me["id"], secret="nope")
        self.assertEqual(r["t"], "error")

    async def test_bad_input_is_an_error_not_a_crash(self):
        b = await self.bot()
        for msg in (dict(t="handoff_new", games="x"), dict(t="handoff_new", games=[5]), dict(t="handoff_new", games=[{"code": 5}]),
                    dict(t="handoff_claim"), dict(t="handoff_claim", code=[1]), dict(t="handoff_new", id=5, secret=5)):
            self.assertEqual((await self.ask(b, **msg))["t"], "error", msg)
        self.assertEqual((await self.ask(b, t="profile_new", name="Still"))["t"], "profile")

    async def test_guessing_codes_is_limited(self):
        b = await self.bot()
        for _ in range(10):
            self.assertEqual((await self.ask(b, t="handoff_claim", code="ZZZZZZZZ"))["t"], "error")
        r = await self.ask(b, t="handoff_claim", code="ZZZZZZZZ")
        self.assertIn("Too many", r["msg"])

    async def test_issuing_codes_is_limited(self):
        old, me = await self.person()
        for _ in range(10):
            self.assertEqual((await self.ask(old, t="handoff_new", **me))["t"], "handoff")
        self.assertEqual((await self.ask(old, t="handoff_new", **me))["t"], "error")
