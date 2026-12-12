"""Browser notifications: the Web Push pieces on their own (addresses, encryption, VAPID), then registration and the turn nudge."""
import asyncio
import base64
import dataclasses
import json
import os
import stat
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from aiohttp.test_utils import TestClient, TestServer
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.hazmat.primitives.asymmetric.utils import encode_dss_signature
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from cryptography.hazmat.primitives.kdf.hkdf import HKDF

import push
import webpush
from server import make_app
from cpu import choose_action
from test_push import Fake, FakeSender
from test_slow import SlowBase

ENDPOINT = "https://fcm.googleapis.com/fcm/send/abc123"


def point(key):
    return key.public_key().public_bytes(serialization.Encoding.X962, serialization.PublicFormat.UncompressedPoint)


def subscription(endpoint=ENDPOINT):
    """A browser's side of a subscription: its private key and auth secret, and the string we would store."""
    ua = ec.generate_private_key(ec.SECP256R1())
    auth = os.urandom(16)
    return ua, auth, webpush.make_device(endpoint, webpush.b64e(point(ua)), webpush.b64e(auth))


def decrypt(body, ua_private, auth):
    """What a browser does with a push message (RFC 8291 section 3.4), written out independently of encrypt()."""
    salt, rs, idlen = body[:16], int.from_bytes(body[16:20], "big"), body[20]
    as_public, ciphertext = body[21:21 + idlen], body[21 + idlen:]
    assert rs == 4096 and idlen == 65
    shared = ua_private.exchange(ec.ECDH(), ec.EllipticCurvePublicKey.from_encoded_point(ec.SECP256R1(), as_public))
    ikm = HKDF(hashes.SHA256(), 32, auth, b"WebPush: info\x00" + point(ua_private) + as_public).derive(shared)
    cek = HKDF(hashes.SHA256(), 16, salt, b"Content-Encoding: aes128gcm\x00").derive(ikm)
    nonce = HKDF(hashes.SHA256(), 12, salt, b"Content-Encoding: nonce\x00").derive(ikm)
    plain = AESGCM(cek).decrypt(nonce, ciphertext, None)
    assert plain.endswith(b"\x02")
    return plain[:-1]


class Addresses(unittest.TestCase):
    def test_only_the_browser_makers_push_services_are_allowed(self):
        for ok in ("https://fcm.googleapis.com/fcm/send/x", "https://updates.push.services.mozilla.com/wpush/v2/x",
                   "https://web.push.apple.com/QAbc", "https://wns2-par02p.notify.windows.com/w/?token=x", "https://fcm.googleapis.com:443/x"):
            self.assertTrue(webpush.endpoint_allowed(ok), ok)
        for bad in ("http://fcm.googleapis.com/x", "https://example.com/x", "https://fcm.googleapis.com.evil.example/x",
                    "https://evilfcm.googleapis.com/x", "https://xpush.apple.com/x", "https://push.apple.com/x", "https://localhost/x",
                    "https://127.0.0.1/x", "https://169.254.169.254/latest", "https://user:pw@fcm.googleapis.com/x",
                    "https://fcm.googleapis.com:8443/x", "https://fcm.googleapis.com@evil.example/x", "ftp://fcm.googleapis.com/x",
                    "", "fcm.googleapis.com", "https:///x", None, 5):
            self.assertFalse(webpush.endpoint_allowed(bad), bad)

    def test_a_subscription_survives_the_round_trip(self):
        ua, auth, device = subscription()
        self.assertTrue(device.startswith("web:") and not any(c.isspace() for c in device))
        self.assertTrue(webpush.is_web_device(device))
        self.assertEqual(webpush.parse_device(device), (ENDPOINT, point(ua), auth))

    def test_damaged_or_unsafe_subscriptions_are_refused(self):
        ua, auth, good = subscription()
        p, a = webpush.b64e(point(ua)), webpush.b64e(auth)
        for bad in (webpush.make_device("https://example.com/x", p, a), webpush.make_device(ENDPOINT, p, webpush.b64e(b"short")),
                    webpush.make_device(ENDPOINT, webpush.b64e(b"\x04" + b"x" * 10), a), webpush.make_device(ENDPOINT, webpush.b64e(b"\x02" + b"x" * 64), a),
                    "web:", "web:%%%", "web:" + webpush.b64e(b"not json"), "web:" + webpush.b64e(b"[]"), "d" * 40, None, 5,
                    "web:" + "A" * 2000):
            self.assertIsNone(webpush.parse_device(bad), bad)
        self.assertFalse(webpush.is_web_device("d" * 40))


class Crypto(unittest.TestCase):
    def test_a_browser_can_read_what_we_encrypt(self):
        ua, auth, device = subscription()
        endpoint, p, a = webpush.parse_device(device)
        body = webpush.encrypt(b'{"title":"t"}', p, a)
        self.assertEqual(decrypt(body, ua, auth), b'{"title":"t"}')

    def test_each_message_uses_fresh_randomness(self):
        ua, auth, device = subscription()
        _, p, a = webpush.parse_device(device)
        one, two = webpush.encrypt(b"same", p, a), webpush.encrypt(b"same", p, a)
        self.assertNotEqual(one, two)
        self.assertEqual((decrypt(one, ua, auth), decrypt(two, ua, auth)), (b"same", b"same"))

    def test_the_wrong_auth_secret_cannot_read_it(self):
        ua, auth, device = subscription()
        _, p, a = webpush.parse_device(device)
        with self.assertRaises(Exception):
            decrypt(webpush.encrypt(b"secret", p, a), ua, os.urandom(16))

    def test_vapid_proves_who_we_are_to_the_push_service(self):
        key = ec.generate_private_key(ec.SECP256R1())
        pub = webpush.b64e(point(key))
        header = webpush.vapid_header(key, pub, "https://fcm.googleapis.com", "https://example.test/kyn/", 1000)
        self.assertTrue(header.startswith("vapid t="))
        jwt, k = header[len("vapid t="):].split(", k=")
        self.assertEqual(k, pub)
        h, c, sig = jwt.split(".")
        raw = webpush.b64d(sig)
        self.assertEqual(len(raw), 64)
        key.public_key().verify(encode_dss_signature(int.from_bytes(raw[:32], "big"), int.from_bytes(raw[32:], "big")),
                                f"{h}.{c}".encode(), ec.ECDSA(hashes.SHA256()))                    # raises if the signature is wrong
        self.assertEqual(json.loads(webpush.b64d(h)), {"typ": "JWT", "alg": "ES256"})
        self.assertEqual(json.loads(webpush.b64d(c)), {"aud": "https://fcm.googleapis.com", "exp": 1000 + 12 * 3600, "sub": "https://example.test/kyn/"})

    def test_push_service_answers_are_classified(self):
        self.assertEqual([webpush.classify(s) for s in (201, 200, 404, 410, 400, 401, 403, 413, 429, 500, 503)],
                         [push.OK, push.OK, push.INVALID, push.INVALID] + [push.FAILED] * 7)


class Keys(unittest.TestCase):
    def test_the_key_is_made_once_kept_private_and_reused(self):
        with tempfile.TemporaryDirectory() as d:
            one = webpush.WebPushSender.load_or_create(d)
            path = os.path.join(d, webpush.KEY_FILE_NAME)
            self.assertEqual(stat.S_IMODE(os.stat(path).st_mode), 0o600)
            self.assertFalse(path.endswith(".json"))                       # saved-game loading ignores it
            two = webpush.WebPushSender.load_or_create(d)
            self.assertEqual(one.public_key, two.public_key)
            self.assertEqual(len(webpush.b64d(one.public_key)), 65)

    def test_it_can_be_switched_off_and_needs_a_folder(self):
        with tempfile.TemporaryDirectory() as d:
            self.assertTrue(webpush.sender_from_env({}, d).enabled)
            self.assertFalse(webpush.sender_from_env({"KYN_WEBPUSH": "off"}, d).enabled)
        self.assertFalse(webpush.sender_from_env({}, None).enabled)

    def test_a_damaged_key_file_turns_it_off_without_a_crash(self):
        with tempfile.TemporaryDirectory() as d:
            with open(os.path.join(d, webpush.KEY_FILE_NAME), "w") as f:
                f.write("not a key")
            self.assertFalse(webpush.sender_from_env({}, d).enabled)

    def test_the_key_file_is_not_mistaken_for_a_saved_game(self):
        from store import Store
        with tempfile.TemporaryDirectory() as d:
            webpush.WebPushSender.load_or_create(d)
            self.assertEqual(Store(d).load_all(), [])


class Sending(unittest.IsolatedAsyncioTestCase):
    def sender(self, replies):
        fake = Fake(replies)
        return webpush.WebPushSender(ec.generate_private_key(ec.SECP256R1()), "https://example.test/", session_factory=fake, now=lambda: 1000), fake

    async def test_it_posts_an_encrypted_message_the_browser_can_read(self):
        s, fake = self.sender([(201, None)])
        ua, auth, device = subscription()
        self.assertEqual(await s.send(device, "Kill Your Neighbor", "It's your turn in game ABCD.", {"type": "turn", "code": "ABCD"}), push.OK)
        (url, kw), = fake.calls
        self.assertEqual(url, ENDPOINT)
        self.assertFalse(kw["allow_redirects"])
        h = kw["headers"]
        self.assertEqual((h["Content-Encoding"], h["TTL"], h["Urgency"]), ("aes128gcm", str(webpush.TTL), "high"))
        self.assertTrue(h["Authorization"].startswith("vapid t=") and h["Authorization"].endswith("k=" + s.public_key))
        self.assertEqual(json.loads(decrypt(kw["data"], ua, auth)),
                         {"title": "Kill Your Neighbor", "body": "It's your turn in game ABCD.", "data": {"type": "turn", "code": "ABCD"}})

    async def test_gone_subscriptions_are_reported_and_other_trouble_is_retried_later(self):
        for status, want in ((410, push.INVALID), (404, push.INVALID), (500, push.FAILED), (403, push.FAILED)):
            s, _ = self.sender([(status, None)])
            self.assertEqual(await s.send(subscription()[2], "t", "b", {}), want, status)

    async def test_something_we_could_never_deliver_to_is_forgotten_without_any_request(self):
        s, fake = self.sender([])
        for device in (webpush.make_device("https://example.com/x", webpush.b64e(b"\x04" * 65), webpush.b64e(b"a" * 16)), "web:junk", "d" * 40):
            self.assertEqual(await s.send(device, "t", "b", {}), push.INVALID)
        self.assertEqual(fake.calls, [])

    async def test_a_network_failure_is_a_failed_send_not_a_crash(self):
        class Boom:
            def __call__(self, **kw): return self
            async def __aenter__(self): return self
            async def __aexit__(self, *a): return False
            def post(self, *a, **kw): raise OSError("down")
        s = webpush.WebPushSender(ec.generate_private_key(ec.SECP256R1()), session_factory=Boom())
        self.assertEqual(await s.send(subscription()[2], "t", "b", {}), push.FAILED)


class Registering(SlowBase):
    async def boot(self, cfg=None):
        self.web = FakeSender()
        self.web.public_key = "PUBLICKEY"
        self.app = make_app(dataclasses.replace(cfg or self.cfg), dev=True, data_dir=self.tmp, pusher=FakeSender(), webpusher=self.web)
        self.client = TestClient(TestServer(self.app))
        await self.client.start_server()

    async def test_status_carries_the_key_pages_need_when_browser_notifications_are_on(self):
        b = await self.bot()
        await b.send(t="push_status")
        m = await b.recv("push_status")
        self.assertEqual((m["enabled"], m["web"], m["vapidKey"]), (True, True, "PUBLICKEY"))
        await self.stop()
        self.app = make_app(dataclasses.replace(self.cfg), dev=True, data_dir=self.tmp, pusher=FakeSender(), webpusher=webpush.NoWebPush())
        self.client = TestClient(TestServer(self.app)); await self.client.start_server()
        b = await self.bot()
        await b.send(t="push_status")
        m = await b.recv("push_status")
        self.assertEqual((m["enabled"], m["web"], m["vapidKey"]), (True, False, None))
        await b.send(t="push_register", code="ABCD", token="x", device=subscription()[2])
        self.assertIn("aren't available", (await b.recv("error"))["msg"])

    async def test_a_seat_holder_registers_and_removes_a_browser(self):
        a, hello, st = await self.create(seats=2, cpus=0)
        code, device = hello["code"], subscription()[2]
        await a.send(t="push_register", code=code, token=hello["token"], device=device)
        self.assertEqual((await a.recv("push_registered", "error"))["t"], "push_registered")
        player = self.room(code).player_by_token(hello["token"])
        self.assertEqual(player.devices, [device])
        await a.send(t="push_unregister", code=code, token=hello["token"], device=device)
        self.assertEqual((await a.recv("push_unregistered", "error"))["t"], "push_unregistered")
        self.assertEqual(player.devices, [])

    async def test_an_address_that_is_not_a_push_service_is_refused(self):
        a, hello, st = await self.create(seats=2, cpus=0)
        ua, auth, _ = subscription()
        for evil in ("https://example.com/x", "http://fcm.googleapis.com/x", "https://169.254.169.254/x", "https://localhost/x"):
            device = webpush.make_device(evil, webpush.b64e(point(ua)), webpush.b64e(auth))
            await a.send(t="push_register", code=hello["code"], token=hello["token"], device=device)
            self.assertIn("can't be notified", (await a.recv("error"))["msg"], evil)
        self.assertEqual(self.room(hello["code"]).player_by_token(hello["token"]).devices, [])

    async def test_a_browser_cannot_register_for_a_seat_it_does_not_hold(self):
        a, hello, st = await self.create(seats=2, cpus=0)
        await a.send(t="push_register", code=hello["code"], token="not-the-token", device=subscription()[2])
        self.assertIn("no longer available", (await a.recv("error"))["msg"])


class Nudge(SlowBase):
    """The turn nudge sends browsers to the web sender and phone apps to the FCM sender."""
    cfg = dataclasses.replace(SlowBase.cfg, push_cooldown=0)

    async def boot(self, cfg=None):
        self.sender = FakeSender()
        self.web = FakeSender()
        self.web.public_key = "PUBLICKEY"
        self.app = make_app(dataclasses.replace(cfg or self.cfg), dev=True, data_dir=self.tmp, pusher=self.sender, webpusher=self.web)
        self.client = TestClient(TestServer(self.app))
        await self.client.start_server()

    async def test_each_device_goes_to_the_right_sender_and_dead_browsers_are_forgotten(self):
        a, hello, st = await self.create(seats=2, cpus=0)
        code = hello["code"]
        g, gh, gst = await self.claim(code, st["invites"]["1"], "Bo")
        bots = {0: (a, hello, st), 1: (g, gh, gst)}
        turn = self.room(code).game.turn
        away = 1 - turn
        ab, ah, _ = bots[away]
        browser = subscription()[2]
        for device in (browser, "d" * 40):
            await ab.send(t="push_register", code=code, token=ah["token"], device=device)
            self.assertEqual((await ab.recv("push_registered", "error"))["t"], "push_registered")
        await ab.ws.close()
        await self.settle(code, 1)
        self.web.answer = push.INVALID
        actor, _, state = bots[turn]
        for _ in range(12):                    # a knock, a suit choice or a skip does not pass the turn, so allow plenty of moves
            await actor.send(t="act", action=choose_action(state["view"]))
            state = await actor.recv("state")
            await asyncio.sleep(0.05)
            if self.room(code).game.turn == away:
                break
        self.assertEqual(self.room(code).game.turn, away)
        for _ in range(100):                      # the sends happen in the background: wait for them
            if self.web.sent and self.sender.sent and "d" * 40 in self.room(code).humanAt[away].devices and browser not in self.room(code).humanAt[away].devices:
                break
            await asyncio.sleep(0.05)
        self.assertEqual([d[0] for d in self.web.sent], [browser])
        self.assertEqual([d[0] for d in self.sender.sent], ["d" * 40])
        self.assertEqual(self.web.sent[0][2:], ("It's your turn in game %s." % code, {"type": "turn", "code": code}))
        self.assertEqual(self.room(code).humanAt[away].devices, ["d" * 40])        # only the dead browser was dropped


if __name__ == "__main__":
    unittest.main()
