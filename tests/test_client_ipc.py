import sys
import unittest
from pathlib import Path

# Under `python -I`, exercise the installed wheels without shadowing them
# with the checkout (which always has the protocol schema on disk).
if not sys.flags.isolated:
    ROOT = Path(__file__).resolve().parents[1]
    sys.path.insert(0, str(ROOT / "core"))
    sys.path.insert(0, str(ROOT / "clients" / "windows"))

from typi3t_client.ipc import CoreError, VoiceClient
from voicecore.asr import FakeTranscriber
from voicecore.server import VoiceServer


class IpcClientTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.server = VoiceServer(FakeTranscriber("سلام علي"), token="secret")
        await self.server.start()
        self.client = VoiceClient(port=self.server.port, token="secret", timeout=10.0)

    async def asyncTearDown(self):
        await self.server.close()

    async def test_handshake(self):
        hello = await self.client.handshake()
        self.assertEqual(hello["type"], "hello.ok")
        self.assertIn("dictation", hello["server"]["capabilities"])

    async def test_deliver_returns_final(self):
        event = await self.client.deliver(b"\x00\x00" * 16000)
        self.assertEqual(event["type"], "final")
        self.assertEqual(event["text"], "سلام علی")
        self.assertEqual(event["duration_ms"], 1000)

    async def test_rejects_wrong_token(self):
        client = VoiceClient(port=self.server.port, token="wrong", timeout=5.0)
        with self.assertRaises(CoreError) as ctx:
            await client.handshake()
        self.assertEqual(ctx.exception.code, "AUTH_FAILED")

    async def test_rejects_empty_audio(self):
        with self.assertRaises(CoreError) as ctx:
            await self.client.deliver(b"")
        self.assertEqual(ctx.exception.code, "INVALID_MESSAGE")

    async def test_rejects_odd_pcm(self):
        with self.assertRaises(CoreError):
            await self.client.deliver(b"\x00")

    async def test_unreachable_core(self):
        client = VoiceClient(port=1, token="x", timeout=2.0)
        with self.assertRaises(CoreError) as ctx:
            await client.handshake()
        self.assertEqual(ctx.exception.code, "NETWORK_ERROR")


if __name__ == "__main__":
    unittest.main()
