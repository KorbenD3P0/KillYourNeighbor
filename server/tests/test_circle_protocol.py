"""Circles over the wire: make, join by code, see the board, leave, and what strangers can't do."""
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from test_results import play_match
from test_server import Base
from test_slow import SlowBase

REPLIES = ("circle", "circles", "profile", "error")


class CircleProtocol(Base):
    async def ask(self, bot, **msg):
        await bot.send(**msg)
        return await bot.recv(*REPLIES)

    async def person(self, name):
        b = await self.bot()
        m = await self.ask(b, t="profile_new", name=name)
        return b, {"id": m["id"], "secret": m["secret"]}

    async def test_make_join_and_see_the_board(self):
        ann, a = await self.person("Ann")
        bo, b = await self.person("Bo")
        made = await self.ask(ann, t="circle_new", name="House", **a)
        self.assertEqual((made["t"], made["name"], made["owner"], len(made["board"])), ("circle", "House", True, 1))
        joined = await self.ask(bo, t="circle_join", code=made["code"].lower(), **b)
        self.assertEqual((joined["t"], joined["owner"], [r["name"] for r in joined["board"]]), ("circle", False, ["Ann", "Bo"]))
        listed = await self.ask(bo, t="circle_list", **b)
        self.assertEqual([(c["name"], c["members"], c["owner"]) for c in listed["circles"]], [("House", 2, False)])
        again = await self.ask(ann, t="circle_get", circle=made["id"], **a)
        self.assertEqual(len(again["board"]), 2)
        self.assertNotIn(a["secret"], str(again))
        self.assertNotIn(b["secret"], str(again))

    async def test_every_message_needs_the_right_secret(self):
        ann, a = await self.person("Ann")
        made = await self.ask(ann, t="circle_new", name="House", **a)
        for msg in (dict(t="circle_list"), dict(t="circle_get", circle=made["id"]), dict(t="circle_new", name="X"), dict(t="circle_join", code=made["code"])):
            r = await self.ask(ann, id=a["id"], secret="nope", **msg)
            self.assertEqual(r["t"], "error", msg)

    async def test_a_non_member_cannot_read_or_change_a_circle(self):
        ann, a = await self.person("Ann")
        cy, c = await self.person("Cy")
        made = await self.ask(ann, t="circle_new", name="House", **a)
        for msg in (dict(t="circle_get", circle=made["id"]), dict(t="circle_leave", circle=made["id"]),
                    dict(t="circle_rename", circle=made["id"], name="Mine"), dict(t="circle_remove", circle=made["id"], member=a["id"])):
            r = await self.ask(cy, **msg, **c)
            self.assertEqual(r["t"], "error", msg)

    async def test_bad_input_is_an_error_not_a_crash(self):
        ann, a = await self.person("Ann")
        for msg in (dict(t="circle_get"), dict(t="circle_get", circle="1"), dict(t="circle_get", circle=True), dict(t="circle_get", circle=999),
                    dict(t="circle_new"), dict(t="circle_new", name=5), dict(t="circle_join", code=[1]), dict(t="circle_remove", circle=1, member=5)):
            r = await self.ask(ann, **msg, **a)
            self.assertEqual(r["t"], "error", msg)
        self.assertEqual((await self.ask(ann, t="circle_list", **a))["t"], "circles")      # still connected and working

    async def test_leave_remove_and_rename(self):
        ann, a = await self.person("Ann")
        bo, b = await self.person("Bo")
        cy, c = await self.person("Cy")
        made = await self.ask(ann, t="circle_new", name="House", **a)
        await self.ask(bo, t="circle_join", code=made["code"], **b)
        await self.ask(cy, t="circle_join", code=made["code"], **c)
        self.assertEqual((await self.ask(bo, t="circle_rename", circle=made["id"], name="Hi", **b))["t"], "error")
        self.assertEqual((await self.ask(ann, t="circle_rename", circle=made["id"], name="Home", **a))["name"], "Home")
        out = await self.ask(ann, t="circle_remove", circle=made["id"], member=c["id"], **a)
        self.assertEqual([r["name"] for r in out["board"]], ["Ann", "Bo"])
        left = await self.ask(bo, t="circle_leave", circle=made["id"], **b)
        self.assertEqual((left["t"], left["circles"]), ("circles", []))

    async def test_guessing_codes_is_limited(self):
        ann, a = await self.person("Ann")
        for _ in range(10):
            self.assertEqual((await self.ask(ann, t="circle_join", code="ZZZZZZ", **a))["t"], "error")
        r = await self.ask(ann, t="circle_join", code="ZZZZZZ", **a)
        self.assertIn("Too many", r["msg"])

    async def test_a_deleted_profile_leaves_its_circles(self):
        ann, a = await self.person("Ann")
        bo, b = await self.person("Bo")
        made = await self.ask(ann, t="circle_new", name="House", **a)
        await self.ask(bo, t="circle_join", code=made["code"], **b)
        await ann.send(t="profile_delete", **a)
        await ann.recv("profile_deleted")
        now = await self.ask(bo, t="circle_get", circle=made["id"], **b)
        self.assertEqual(([r["name"] for r in now["board"]], now["owner"]), (["Bo"], True))
