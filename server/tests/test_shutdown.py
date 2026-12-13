"""A real server process must stop quickly on SIGTERM even while players are connected (systemd gives it only a few seconds)."""
import asyncio
import json
import os
import signal
import socket
import subprocess
import sys
import tempfile
import time
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

import aiohttp

SERVER = os.path.join(os.path.dirname(__file__), "..", "server.py")


def free_port():
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


class Shutdown(unittest.IsolatedAsyncioTestCase):
    async def test_sigterm_stops_the_server_quickly_with_players_connected(self):
        port = free_port()
        with tempfile.TemporaryDirectory() as data:
            env = dict(os.environ, KYN_DEV="1", KYN_PORT=str(port), KYN_HOST="127.0.0.1", KYN_DATA_DIR=data)
            proc = subprocess.Popen([sys.executable, SERVER], env=env, stderr=subprocess.PIPE)
            try:
                async with aiohttp.ClientSession() as http:
                    for _ in range(100):
                        try:
                            async with http.get(f"http://127.0.0.1:{port}/health"):
                                break
                        except aiohttp.ClientError:
                            await asyncio.sleep(0.1)
                    else:
                        self.fail("the server never came up")
                    sockets = []
                    for name in ("Ann", "Bo"):
                        ws = await http.ws_connect(f"ws://127.0.0.1:{port}/ws")
                        await ws.send_str(json.dumps({"t": "create", "name": name, "mode": "slow", "seats": 2}))
                        await ws.receive(timeout=5)
                        sockets.append(ws)
                    started = time.time()
                    proc.send_signal(signal.SIGTERM)
                    for ws in sockets:             # a client is told the connection is going away, not that the game ended
                        closed = False
                        while not closed:
                            msg = await ws.receive(timeout=8)
                            self.assertNotIn('"closed"', str(msg.data) if msg.type == aiohttp.WSMsgType.TEXT else "")
                            closed = msg.type in (aiohttp.WSMsgType.CLOSE, aiohttp.WSMsgType.CLOSED, aiohttp.WSMsgType.CLOSING)
                    code = await asyncio.get_running_loop().run_in_executor(None, lambda: proc.wait(timeout=8))
                    took = time.time() - started
                self.assertEqual(code, 0)
                self.assertLess(took, 6, f"took {took:.1f}s to stop")
                self.assertTrue([f for f in os.listdir(data) if f.endswith(".json")],
                                "the take-your-time game was not left saved")
            finally:
                if proc.poll() is None:
                    proc.kill()
                proc.wait()
                proc.stderr.close()


if __name__ == "__main__":
    unittest.main()
