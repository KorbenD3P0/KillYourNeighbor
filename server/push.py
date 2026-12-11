"""Phone notifications ("it's your turn"), sent through Firebase Cloud Messaging (FCM).

Devices register an FCM token against a seat they hold (see Room.add_device); when it becomes that seat's turn in a take-your-time
game and nobody is connected for it, the room asks the sender to deliver a short message. The message says only that it is your turn
in game CODE: no hands, no names, no chat. FCM tokens identify a device, so they are kept with the saved game only while the seat exists.

Sending needs a Google service account (a JSON key for a Firebase project). Without one the sender is off: registrations are refused
so no app believes it will be notified. The key is read from the file named by KYN_FCM_SERVICE_ACCOUNT and never logged.
"""
import asyncio
import base64
import json
import os
import sys
import time

import aiohttp

SCOPE = "https://www.googleapis.com/auth/firebase.messaging"
TOKEN_URL = "https://oauth2.googleapis.com/token"
SEND_URL = "https://fcm.googleapis.com/v1/projects/{project}/messages:send"

OK, INVALID, FAILED = "ok", "invalid", "failed"       # results of one delivery: sent / the device is gone (forget it) / try again later


def _b64(data):
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode()


def signed_jwt(account, now):
    """The RS256 JWT Google exchanges for an access token (service account flow). `account` is the parsed key file."""
    from cryptography.hazmat.primitives import hashes, serialization
    from cryptography.hazmat.primitives.asymmetric import padding
    header = _b64(json.dumps({"alg": "RS256", "typ": "JWT"}).encode())
    claims = _b64(json.dumps({"iss": account["client_email"], "scope": SCOPE, "aud": TOKEN_URL,
                              "iat": int(now), "exp": int(now) + 3600}).encode())
    key = serialization.load_pem_private_key(account["private_key"].encode(), password=None)
    sig = key.sign(f"{header}.{claims}".encode(), padding.PKCS1v15(), hashes.SHA256())
    return f"{header}.{claims}.{_b64(sig)}"


def message_body(device, title, body, data):
    """One FCM v1 message. Data values must be strings."""
    return {"message": {"token": device, "notification": {"title": title, "body": body},
                        "data": {k: str(v) for k, v in data.items()},
                        "android": {"priority": "high", "notification": {"channel_id": "turns"}}}}


def classify(status, payload):
    """Map FCM's answer to OK / INVALID (the token will never work again) / FAILED (transient)."""
    if 200 <= status < 300:
        return OK
    err = ""
    if isinstance(payload, dict):
        err = str((payload.get("error") or {}).get("status", ""))
        for d in (payload.get("error") or {}).get("details", []) or []:
            if isinstance(d, dict) and d.get("errorCode") == "UNREGISTERED":
                return INVALID
    return INVALID if err in ("NOT_FOUND", "INVALID_ARGUMENT", "UNREGISTERED") else FAILED


class FcmSender:
    enabled = True

    def __init__(self, account, session_factory=aiohttp.ClientSession, now=time.time):
        self.account, self.project = account, account["project_id"]
        self.session_factory, self.now = session_factory, now
        self._token, self._expires = None, 0
        self._lock = asyncio.Lock()

    @classmethod
    def from_file(cls, path):
        with open(path, encoding="utf-8") as f:
            account = json.load(f)
        for k in ("client_email", "private_key", "project_id"):
            if not isinstance(account.get(k), str):
                raise ValueError(f"the service account file has no {k}")
        return cls(account)

    async def _access_token(self, session):
        async with self._lock:
            if self._token and self.now() < self._expires - 60:
                return self._token
            assertion = signed_jwt(self.account, self.now())
            async with session.post(TOKEN_URL, data={"grant_type": "urn:ietf:params:oauth:grant-type:jwt-bearer", "assertion": assertion}) as r:
                payload = await r.json(content_type=None)
                if r.status != 200 or "access_token" not in payload:
                    raise RuntimeError(f"Google refused the service account ({r.status})")
            self._token, self._expires = payload["access_token"], self.now() + int(payload.get("expires_in", 3600))
            return self._token

    async def send(self, device, title, body, data):
        try:
            async with self.session_factory(timeout=aiohttp.ClientTimeout(total=10)) as session:
                token = await self._access_token(session)
                async with session.post(SEND_URL.format(project=self.project), json=message_body(device, title, body, data),
                                        headers={"Authorization": f"Bearer {token}"}) as r:
                    return classify(r.status, await r.json(content_type=None))
        except Exception as e:                      # a notification must never hurt the game
            print(f"kyn: push failed: {type(e).__name__}", file=sys.stderr)
            return FAILED


class NoSender:
    """Used when no service account is configured: nothing is sent and registrations are refused."""
    enabled = False

    async def send(self, device, title, body, data):
        return FAILED


KEY_FILE_NAME = "fcm-service-account.key"     # looked for in the data folder when no path is configured; not .json, so saved-game loading ignores it


def sender_from_env(env, data_dir=None):
    """The FCM sender if a service account key is configured (KYN_FCM_SERVICE_ACCOUNT, else KEY_FILE_NAME in the data folder), else a no-op."""
    path = env.get("KYN_FCM_SERVICE_ACCOUNT")
    if not path and data_dir:
        candidate = os.path.join(data_dir, KEY_FILE_NAME)
        path = candidate if os.path.isfile(candidate) else None
    if not path:
        return NoSender()
    try:
        return FcmSender.from_file(path)
    except Exception as e:
        print(f"kyn: push notifications are off, cannot use the service account file: {type(e).__name__}", file=sys.stderr)
        return NoSender()
