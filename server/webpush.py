"""Browser notifications ("it's your turn"), sent with the Web Push standard (RFC 8030, VAPID RFC 8292, encryption RFC 8291).

A browser that allows notifications gives the page a subscription: an address at its maker's push service (Google, Mozilla, Apple,
Microsoft) plus two keys. The page sends that to us; we keep it with the seat, like a phone token (see Room.add_device), as the
string "web:" + base64url(JSON {e: endpoint, p: p256dh, a: auth}). When it becomes that seat's turn we encrypt a short message to
the browser's key and post it to the address. The message says only that it is your turn in game CODE.

Because the address comes from a client, we only ever post to the known push services (see endpoint_allowed): otherwise a
registration could point this server at any address it can reach.

Our own identity is a VAPID key pair, created on first start inside the data folder (webpush-vapid.key, mode 0600) and never sent
anywhere; the public half is given to pages so a subscription can only be used by us. Set KYN_WEBPUSH=off to disable it.
"""
import base64
import json
import os
import sys
import time
from urllib.parse import urlsplit

import aiohttp

from push import FAILED, INVALID, OK

KEY_FILE_NAME = "webpush-vapid.key"
DEFAULT_SUBJECT = "https://dienamic-engine.com/kyn/"       # who we are, per RFC 8292; a mailto: address is also allowed
PREFIX = "web:"
TTL = 12 * 3600                                            # how long a push service holds a message for an offline browser
MAX_DEVICE_CHARS = 1536

# the push services browsers use; nothing else is ever contacted
_EXACT_HOSTS = {"fcm.googleapis.com"}
_HOST_SUFFIXES = (".push.services.mozilla.com", ".push.apple.com", ".notify.windows.com")


def b64e(data):
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode()


def b64d(text):
    return base64.urlsafe_b64decode(text + "=" * (-len(text) % 4))


def endpoint_allowed(url):
    """True only for an https address at one of the browser makers' push services (default port, no credentials)."""
    try:
        u = urlsplit(url)
        host = (u.hostname or "").lower()
        if u.scheme != "https" or u.username or u.password or u.port not in (None, 443) or not host:
            return False
        return host in _EXACT_HOSTS or host.endswith(_HOST_SUFFIXES)
    except (ValueError, TypeError, AttributeError):
        return False


def make_device(endpoint, p256dh, auth):
    """The string stored with a seat. `p256dh` and `auth` are the base64url strings from the browser's subscription."""
    return PREFIX + b64e(json.dumps({"e": endpoint, "p": p256dh, "a": auth}, separators=(",", ":")).encode())


def parse_device(device):
    """(endpoint, p256dh bytes, auth bytes) from a stored string, or None if it is not a usable, allowed subscription."""
    try:
        if not isinstance(device, str) or not device.startswith(PREFIX) or len(device) > MAX_DEVICE_CHARS:
            return None
        d = json.loads(b64d(device[len(PREFIX):]))
        endpoint, p, a = d["e"], b64d(d["p"]), b64d(d["a"])
        if not isinstance(endpoint, str) or not endpoint_allowed(endpoint):
            return None
        if len(p) != 65 or p[0] != 4 or len(a) != 16:
            return None
        return endpoint, p, a
    except (ValueError, KeyError, TypeError):
        return None


def is_web_device(device):
    return isinstance(device, str) and device.startswith(PREFIX)


def encrypt(payload, ua_public, auth_secret, salt=None, as_private=None):
    """RFC 8291 "aes128gcm" encryption of one small message to a browser's public key and auth secret."""
    from cryptography.hazmat.primitives import hashes, serialization
    from cryptography.hazmat.primitives.asymmetric import ec
    from cryptography.hazmat.primitives.ciphers.aead import AESGCM
    from cryptography.hazmat.primitives.kdf.hkdf import HKDF
    salt = salt if salt is not None else os.urandom(16)
    as_private = as_private or ec.generate_private_key(ec.SECP256R1())
    as_public = as_private.public_key().public_bytes(serialization.Encoding.X962, serialization.PublicFormat.UncompressedPoint)
    ua_key = ec.EllipticCurvePublicKey.from_encoded_point(ec.SECP256R1(), ua_public)
    shared = as_private.exchange(ec.ECDH(), ua_key)
    ikm = HKDF(hashes.SHA256(), 32, auth_secret, b"WebPush: info\x00" + ua_public + as_public).derive(shared)
    cek = HKDF(hashes.SHA256(), 16, salt, b"Content-Encoding: aes128gcm\x00").derive(ikm)
    nonce = HKDF(hashes.SHA256(), 12, salt, b"Content-Encoding: nonce\x00").derive(ikm)
    ciphertext = AESGCM(cek).encrypt(nonce, payload + b"\x02", None)      # 0x02 closes the only record
    return salt + (4096).to_bytes(4, "big") + bytes([len(as_public)]) + as_public + ciphertext


def vapid_header(private_key, public_b64, audience, subject, now):
    """The Authorization header proving who we are to the push service (RFC 8292)."""
    from cryptography.hazmat.primitives import hashes
    from cryptography.hazmat.primitives.asymmetric import ec
    from cryptography.hazmat.primitives.asymmetric.utils import decode_dss_signature
    head = b64e(json.dumps({"typ": "JWT", "alg": "ES256"}, separators=(",", ":")).encode())
    claims = b64e(json.dumps({"aud": audience, "exp": int(now) + 12 * 3600, "sub": subject}, separators=(",", ":")).encode())
    r, s = decode_dss_signature(private_key.sign(f"{head}.{claims}".encode(), ec.ECDSA(hashes.SHA256())))
    return f"vapid t={head}.{claims}.{b64e(r.to_bytes(32, 'big') + s.to_bytes(32, 'big'))}, k={public_b64}"


def classify(status):
    """201 is accepted. 404 and 410 mean the subscription is gone for good; anything else is treated as a passing failure."""
    if 200 <= status < 300:
        return OK
    return INVALID if status in (404, 410) else FAILED


class WebPushSender:
    enabled = True

    def __init__(self, private_key, subject=DEFAULT_SUBJECT, session_factory=aiohttp.ClientSession, now=time.time):
        from cryptography.hazmat.primitives import serialization
        self.private_key, self.subject = private_key, subject
        self.public_key = b64e(private_key.public_key().public_bytes(serialization.Encoding.X962, serialization.PublicFormat.UncompressedPoint))
        self.session_factory, self.now = session_factory, now

    @classmethod
    def load_or_create(cls, data_dir, subject=DEFAULT_SUBJECT):
        """The sender using the key in `data_dir`, making the key (mode 0600) the first time."""
        from cryptography.hazmat.primitives import serialization
        from cryptography.hazmat.primitives.asymmetric import ec
        path = os.path.join(data_dir, KEY_FILE_NAME)
        if os.path.isfile(path):
            with open(path, "rb") as f:
                key = serialization.load_pem_private_key(f.read(), password=None)
        else:
            key = ec.generate_private_key(ec.SECP256R1())
            pem = key.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, serialization.NoEncryption())
            fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
            with os.fdopen(fd, "wb") as f:
                f.write(pem)
        return cls(key, subject)

    async def send(self, device, title, body, data):
        sub = parse_device(device)
        if sub is None:
            return INVALID                                  # not something we could ever deliver to: forget it
        endpoint, p256dh, auth = sub
        try:
            payload = json.dumps({"title": title, "body": body, "data": {k: str(v) for k, v in data.items()}}, separators=(",", ":")).encode()
            u = urlsplit(endpoint)
            headers = {"Authorization": vapid_header(self.private_key, self.public_key, f"{u.scheme}://{u.netloc}", self.subject, self.now()),
                       "Content-Encoding": "aes128gcm", "Content-Type": "application/octet-stream", "TTL": str(TTL), "Urgency": "high"}
            async with self.session_factory(timeout=aiohttp.ClientTimeout(total=10)) as session:
                async with session.post(endpoint, data=encrypt(payload, p256dh, auth), headers=headers, allow_redirects=False) as r:
                    result = classify(r.status)
                    if result == FAILED:
                        print(f"kyn: web push refused with status {r.status}", file=sys.stderr)
                    return result
        except Exception as e:                              # a notification must never hurt the game
            print(f"kyn: web push failed: {type(e).__name__}", file=sys.stderr)
            return FAILED


class NoWebPush:
    enabled = False
    public_key = None

    async def send(self, device, title, body, data):
        return FAILED


def sender_from_env(env, data_dir=None):
    """Web push is on whenever there is a data folder to keep the key in, unless KYN_WEBPUSH=off."""
    if env.get("KYN_WEBPUSH", "").lower() == "off" or not data_dir:
        return NoWebPush()
    try:
        return WebPushSender.load_or_create(data_dir, env.get("KYN_WEBPUSH_SUBJECT") or DEFAULT_SUBJECT)
    except Exception as e:
        print(f"kyn: browser notifications are off, cannot use the key: {type(e).__name__}", file=sys.stderr)
        return NoWebPush()
