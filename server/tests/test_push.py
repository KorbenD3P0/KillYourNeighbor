"""Phone notifications: the FCM pieces on their own, then the turn nudge end to end with a fake sender."""
import asyncio
import base64
import dataclasses
import json
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from aiohttp.test_utils import TestClient, TestServer
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import padding, rsa

import push
from server import make_app
from cpu import choose_action
from test_server import Bot
from test_slow import SlowBase

DEVICE = "d" * 40
OTHER = "e" * 40


def make_account():
    key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    pem = key.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, serialization.NoEncryption()).decode()
    return key.public_key(), {"client_email": "svc@proj.iam.gserviceaccount.com", "private_key": pem, "project_id": "proj"}


def unb64(s):
    return base64.urlsafe_b64decode(s + "=" * (-len(s) % 4))


class Pieces(unittest.TestCase):
    def test_the_jwt_is_a_valid_rs256_token_for_the_service_account(self):
        pub, account = make_account()
        h, c, sig = push.signed_jwt(account, 1000).split(".")
        pub.verify(unb64(sig), f"{h}.{c}".encode(), padding.PKCS1v15(), hashes.SHA256())       # raises if the signature is wrong
        self.assertEqual(json.loads(unb64(h)), {"alg": "RS256", "typ": "JWT"})
        claims = json.loads(unb64(c))
        self.assertEqual((claims["iss"], claims["scope"], claims["aud"], claims["exp"] - claims["iat"]),
                         ("svc@proj.iam.gserviceaccount.com", push.SCOPE, push.TOKEN_URL, 3600))

    def test_the_message_names_the_game_only(self):
        m = push.message_body("tok", "Title", "Body", {"code": "ABCD", "n": 3})["message"]
        self.assertEqual((m["token"], m["notification"], m["data"]), ("tok", {"title": "Title", "body": "Body"}, {"code": "ABCD", "n": "3"}))
        self.assertEqual(m["android"]["notification"]["channel_id"], "turns")

    def test_fcm_answers_are_classified(self):
        self.assertEqual(push.classify(200, {}), push.OK)
        self.assertEqual(push.classify(404, {"error": {"status": "NOT_FOUND"}}), push.INVALID)
        self.assertEqual(push.classify(400, {"error": {"status": "INVALID_ARGUMENT"}}), push.INVALID)
        self.assertEqual(push.classify(404, {"error": {"status": "X", "details": [{"errorCode": "UNREGISTERED"}]}}), push.INVALID)
        self.assertEqual(push.classify(503, {"error": {"status": "UNAVAILABLE"}}), push.FAILED)
        self.assertEqual(push.classify(500, None), push.FAILED)

    def test_without_a_key_the_sender_is_off(self):
        self.assertFalse(push.sender_from_env({}).enabled)
        self.assertFalse(push.sender_from_env({"KYN_FCM_SERVICE_ACCOUNT": "/nonexistent.json"}).enabled)

    def test_a_key_file_turns_it_on_and_a_bad_one_does_not(self):
        import tempfile
        _, account = make_account()
        with tempfile.TemporaryDirectory() as d:
            good, bad = os.path.join(d, "good.json"), os.path.join(d, "bad.json")
            json.dump(account, open(good, "w")); json.dump({"client_email": "x"}, open(bad, "w"))
            self.assertTrue(push.sender_from_env({"KYN_FCM_SERVICE_ACCOUNT": good}).enabled)
            self.assertFalse(push.sender_from_env({"KYN_FCM_SERVICE_ACCOUNT": bad}).enabled)


    def test_the_key_is_found_in_the_data_folder_without_any_setting(self):
        import tempfile
        _, account = make_account()
        with tempfile.TemporaryDirectory() as d:
            self.assertFalse(push.sender_from_env({}, d).enabled)                       # nothing there yet
            json.dump(account, open(os.path.join(d, push.KEY_FILE_NAME), "w"))
            self.assertTrue(push.sender_from_env({}, d).enabled)
            self.assertFalse(push.sender_from_env({"KYN_FCM_SERVICE_ACCOUNT": "/nonexistent.json"}, d).enabled)   # an explicit path wins, even a bad one

    def test_the_key_file_is_not_mistaken_for_a_saved_game(self):
        import tempfile
        from store import Store
        _, account = make_account()
        with tempfile.TemporaryDirectory() as d:
            json.dump(account, open(os.path.join(d, push.KEY_FILE_NAME), "w"))
            self.assertEqual(Store(d).load_all(), [])


class Fake:
    """Stands in for aiohttp's session so FcmSender can be driven without a network."""
    def __init__(self, replies):
        self.replies, self.calls = replies, []

    def __call__(self, **kw):
        return self

    async def __aenter__(self):
        return self

    async def __aexit__(self, *a):
        return False

    def post(self, url, **kw):
        self.calls.append((url, kw))
        status, payload = self.replies.pop(0)
        outer = self

        class R:
            status = None
            async def __aenter__(s):
                s.status = status
                return s
            async def __aexit__(s, *a):
                return False
            async def json(s, content_type=None):
                return payload
        return R()


class Sending(unittest.IsolatedAsyncioTestCase):
    async def test_it_gets_a_token_once_then_sends_and_reports_dead_devices(self):
        _, account = make_account()
        fake = Fake([(200, {"access_token": "AT", "expires_in": 3600}), (200, {}), (404, {"error": {"status": "NOT_FOUND"}}), (503, {})])
        s = push.FcmSender(account, session_factory=fake, now=lambda: 1000)
        self.assertEqual(await s.send("t1", "T", "B", {"code": "A"}), push.OK)
        self.assertEqual(await s.send("t2", "T", "B", {"code": "A"}), push.INVALID)
        self.assertEqual(await s.send("t3", "T", "B", {"code": "A"}), push.FAILED)
        urls = [u for u, _ in fake.calls]
        self.assertEqual(urls[0], push.TOKEN_URL)
        self.assertEqual(urls.count(push.TOKEN_URL), 1)                       # the access token was reused
        self.assertTrue(all("/projects/proj/" in u for u in urls[1:]))
        self.assertEqual(fake.calls[1][1]["headers"], {"Authorization": "Bearer AT"})

    async def test_a_refused_service_account_is_a_failed_send_not_a_crash(self):
        _, account = make_account()
        s = push.FcmSender(account, session_factory=Fake([(401, {"error": "bad"})]), now=lambda: 1000)
        self.assertEqual(await s.send("t", "T", "B", {}), push.FAILED)


class FakeSender:
    enabled = True

    def __init__(self, answer=push.OK):
        self.sent, self.answer = [], answer

    async def send(self, device, title, body, data):
        self.sent.append((device, title, body, data))
        return self.answer


class Nudges(SlowBase):
    cfg = dataclasses.replace(SlowBase.cfg, push_cooldown=0)
    sender = None

    async def boot(self, cfg=None):
        self.sender = self.sender or FakeSender()
        self.app = make_app(dataclasses.replace(cfg or self.cfg), dev=True, data_dir=self.tmp, pusher=self.sender)
        self.client = TestClient(TestServer(self.app))
        await self.client.start_server()

    async def table(self):
        """Two people in a slow game, with the one NOT on turn ('away') registered for notifications and disconnected."""
        a, hello, st = await self.create(seats=2, cpus=0)
        code = hello["code"]
        g, gh, gst = await self.claim(code, st["invites"]["1"], "Bo")
        bots = {0: (a, hello, st), 1: (g, gh, gst)}
        turn = self.room(code).game.turn
        away = 1 - turn
        ab, ah, _ = bots[away]
        await ab.send(t="push_register", code=code, token=ah["token"], device=DEVICE)
        self.assertEqual((await ab.recv("push_registered", "error"))["t"], "push_registered")
        await ab.ws.close()
        await self.settle(code, 1)
        return code, bots, turn, away

    async def move(self, bot, state):
        await bot.send(t="act", action=choose_action(state["view"]))
        return await bot.recv("state")

    async def test_the_turn_passing_to_an_away_player_sends_one_notification(self):
        code, bots, turn, away = await self.table()
        self.assertEqual(self.sender.sent, [])
        actor, _, st = bots[turn]
        for _ in range(12):                    # a knock, a suit choice or a skip does not pass the turn, so allow plenty of moves
            st = await self.move(actor, st)
            await asyncio.sleep(0.05)
            if self.room(code).game.turn == away:
                break
        self.assertEqual(self.room(code).game.turn, away)
        for _ in range(100):
            if self.sender.sent:
                break
            await asyncio.sleep(0.05)
        self.assertEqual(self.sender.sent, [(DEVICE, "Kill Your Neighbor", f"It's your turn in game {code}.", {"type": "turn", "code": code})])
        self.assertNotIn("hand", str(self.sender.sent))

    async def test_nobody_is_notified_while_they_are_connected(self):
        a, hello, st = await self.create(seats=2, cpus=0)
        code = hello["code"]
        g, gh, gst = await self.claim(code, st["invites"]["1"], "Bo")
        for bot, h in ((a, hello), (g, gh)):
            await bot.send(t="push_register", code=code, token=h["token"], device=DEVICE + h["token"][:3])
            await bot.recv("push_registered")
        turn = self.room(code).game.turn
        actor, state = (a, st) if turn == 0 else (g, gst)
        await self.move(actor, state)
        await asyncio.sleep(0.05)
        self.assertEqual(self.sender.sent, [])

    async def test_a_dead_device_is_forgotten(self):
        self.sender = FakeSender(push.INVALID)
        await self.stop(); await self.boot()
        code, bots, turn, away = await self.table()
        actor, _, st = bots[turn]
        for _ in range(12):                    # a knock, a suit choice or a skip does not pass the turn, so allow plenty of moves
            st = await self.move(actor, st)
            await asyncio.sleep(0.05)
            if self.room(code).game.turn == away:
                break
        for _ in range(100):                      # the send happens in the background: wait for it rather than guess how long
            if self.sender.sent and not self.room(code).humanAt[away].devices:
                break
            await asyncio.sleep(0.05)
        self.assertEqual(len(self.sender.sent), 1)
        self.assertEqual(self.room(code).humanAt[away].devices, [])

    async def test_devices_survive_a_server_restart(self):
        code, bots, turn, away = await self.table()
        await self.stop(); await self.boot()
        self.assertEqual(self.room(code).humanAt[away].devices, [DEVICE])

    async def test_the_cooldown_stops_notifications_piling_up(self):
        self.cfg = dataclasses.replace(self.cfg, push_cooldown=3600)
        await self.stop(); await self.boot(self.cfg)
        code, bots, turn, away = await self.table()
        self.room(code).humanAt[away].last_push = __import__("time").monotonic()      # they were just told
        actor, _, st = bots[turn]
        for _ in range(12):                    # a knock, a suit choice or a skip does not pass the turn, so allow plenty of moves
            st = await self.move(actor, st)
            await asyncio.sleep(0.05)
            if self.room(code).game.turn == away:
                break
        self.assertEqual(self.sender.sent, [])


class Registering(SlowBase):
    async def boot(self, cfg=None):
        self.sender = FakeSender()
        self.app = make_app(dataclasses.replace(cfg or self.cfg), dev=True, data_dir=self.tmp, pusher=self.sender)
        self.client = TestClient(TestServer(self.app))
        await self.client.start_server()

    async def test_status_says_whether_notifications_are_on(self):
        b = await self.bot()
        await b.send(t="push_status")
        self.assertTrue((await b.recv("push_status"))["enabled"])
        await self.stop()
        self.app = make_app(dataclasses.replace(self.cfg), dev=True, data_dir=self.tmp)       # no key configured
        self.client = TestClient(TestServer(self.app)); await self.client.start_server()
        b = await self.bot()
        await b.send(t="push_status")
        self.assertFalse((await b.recv("push_status"))["enabled"])
        await b.send(t="push_register", code="ABCD", token="x", device=DEVICE)
        self.assertIn("aren't available", (await b.recv("error"))["msg"])

    async def test_only_the_seat_holder_can_register_and_it_can_be_undone(self):
        a, hello, st = await self.create(seats=2, cpus=0)
        code = hello["code"]
        s = await self.bot()
        await s.send(t="push_register", code=code, token="forged", device=DEVICE)
        self.assertEqual((await s.recv("error", "push_registered"))["t"], "error")
        await s.send(t="push_register", code=code, token=hello["token"], device=DEVICE)
        self.assertEqual((await s.recv("error", "push_registered"))["t"], "push_registered")
        await s.send(t="push_register", code=code, token=hello["token"], device=DEVICE)       # again: harmless
        await s.recv("push_registered")
        self.assertEqual(self.room(code).humanAt[0].devices, [DEVICE])
        await s.send(t="push_unregister", code=code, token=hello["token"], device=DEVICE)
        self.assertEqual((await s.recv("push_unregistered", "error"))["t"], "push_unregistered")
        self.assertEqual(self.room(code).humanAt[0].devices, [])

    async def test_bad_devices_and_live_games_are_refused_and_only_five_phones_are_kept(self):
        a, hello, st = await self.create(seats=2, cpus=0)
        code = hello["code"]
        s = await self.bot()
        for bad in ("short", "x" * 1500, "has space " + "x" * 30, 5, None):
            await s.send(t="push_register", code=code, token=hello["token"], device=bad)
            self.assertEqual((await s.recv("error"))["t"], "error", bad)
        for i in range(7):
            await s.send(t="push_register", code=code, token=hello["token"], device=f"{i}" * 30)
            await s.recv("push_registered")
        self.assertEqual(self.room(code).humanAt[0].devices, [f"{i}" * 30 for i in range(2, 7)])
        h = await self.bot()                                            # a live game has no use for this
        await h.send(t="create", name="Live")
        live = await h.recv("hello")
        await s.send(t="push_register", code=live["code"], token=live["token"], device=DEVICE)
        self.assertEqual((await s.recv("error"))["t"], "error")


if __name__ == "__main__":
    unittest.main()
