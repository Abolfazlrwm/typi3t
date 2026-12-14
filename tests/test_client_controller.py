import sys
import time
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "clients" / "windows"))

from typi3t_client.controller import DictationController  # noqa: E402


class SlowApp:
    def __init__(self, delay: float = 0.0, status: str = "done") -> None:
        self.delay = delay
        self.status = status
        self.calls = 0
        self.cancelled = False
        self.last_text = ""
        self.last_status = "idle"
        self._recording = False

    def start(self) -> str:
        self.calls += 1
        time.sleep(self.delay)
        self._recording = True
        self.last_status = "recording"
        return "recording"

    def stop(self) -> str:
        self.calls += 1
        time.sleep(self.delay)
        self._recording = False
        self.last_text = "سلام دنیا"
        self.last_status = self.status
        return self.status

    def toggle(self) -> str:
        return self.stop() if self._recording else self.start()

    def cancel(self) -> None:
        self.cancelled = True

    @property
    def level(self) -> float:
        return 0.5

    @property
    def recording(self) -> bool:
        return self._recording


class StartStopApp:
    def __init__(self, delay: float = 0.0) -> None:
        self.delay = delay
        self.started = 0
        self.stopped = 0
        self.cancelled = False
        self.last_text = ""
        self.last_status = "idle"
        self._recording = False

    @property
    def recording(self) -> bool:
        return self._recording

    @property
    def level(self) -> float:
        return 0.0

    def start(self) -> str:
        self.started += 1
        time.sleep(self.delay)
        self._recording = True
        return "recording"

    def stop(self) -> str:
        self.stopped += 1
        time.sleep(self.delay)
        self._recording = False
        self.last_text = "سلام دنیا"
        self.last_status = "done"
        return "done"

    def toggle(self) -> str:
        return self.stop() if self._recording else self.start()

    def cancel(self) -> None:
        self.cancelled = True


class ControllerTests(unittest.TestCase):
    def _controller(self, app):
        results = []
        controller = DictationController(
            app,
            on_result=lambda status, text: results.append((status, text)),
            log=lambda _message: None,
        )
        return controller.start(), results

    def test_runs_toggle_and_reports_result(self):
        controller, results = self._controller(SlowApp())

        self.assertTrue(controller.request_toggle())
        self.assertTrue(controller.wait_idle(5))
        self.assertTrue(controller.recording)

        self.assertTrue(controller.request_toggle())
        self.assertTrue(controller.wait_idle(5))
        self.assertFalse(controller.recording)
        self.assertEqual(results, [("done", "سلام دنیا")])

        controller.shutdown()

    def test_rejects_second_request_while_pending(self):
        app = SlowApp(delay=0.25)
        controller, results = self._controller(app)

        self.assertTrue(controller.request_toggle())
        self.assertFalse(controller.request_toggle())
        self.assertTrue(controller.wait_idle(5))
        self.assertEqual(app.calls, 1)
        self.assertEqual(results, [])

        controller.shutdown()

    def test_shutdown_cancels_app_and_stops(self):
        app = SlowApp()
        controller, results = self._controller(app)

        controller.shutdown()
        self.assertTrue(app.cancelled)
        self.assertFalse(controller.request_toggle())

    def test_level_is_proxied(self):
        controller, _results = self._controller(SlowApp())
        self.assertEqual(controller.level, 0.5)
        controller.shutdown()

    def test_push_to_talk_start_then_stop(self):
        app = StartStopApp()
        controller, results = self._controller(app)

        self.assertTrue(controller.request_start())
        self.assertTrue(controller.wait_idle(5))
        self.assertTrue(controller.recording)
        self.assertEqual(app.started, 1)

        self.assertFalse(controller.request_start())  # already recording

        self.assertTrue(controller.request_stop())
        self.assertTrue(controller.wait_idle(5))
        self.assertFalse(controller.recording)
        self.assertEqual(app.stopped, 1)
        self.assertEqual(results, [("done", "سلام دنیا")])

        controller.shutdown()

    def test_fast_press_and_release_stops_after_start(self):
        app = StartStopApp(delay=0.1)
        controller, results = self._controller(app)

        self.assertTrue(controller.request_start())
        self.assertTrue(controller.request_stop())  # release before start finished
        self.assertTrue(controller.wait_idle(5))

        self.assertEqual(app.started, 1)
        self.assertEqual(app.stopped, 1)
        self.assertFalse(controller.recording)
        self.assertEqual(len(results), 1)

        controller.shutdown()

    def test_cancel_while_recording_skips_transcription(self):
        app = StartStopApp()
        controller, results = self._controller(app)

        self.assertTrue(controller.request_start())
        self.assertTrue(controller.wait_idle(5))
        self.assertTrue(controller.recording)

        self.assertTrue(controller.request_cancel())
        self.assertTrue(controller.wait_idle(5))
        self.assertTrue(app.cancelled)
        self.assertEqual(app.stopped, 0)
        self.assertEqual(results, [])

        controller.shutdown()

    def test_cancel_without_recording_is_ignored(self):
        app = StartStopApp()
        controller, _results = self._controller(app)

        self.assertFalse(controller.request_cancel())
        self.assertFalse(app.cancelled)

        controller.shutdown()

    def test_stop_without_start_is_ignored(self):
        app = StartStopApp()
        controller, _results = self._controller(app)

        self.assertFalse(controller.request_stop())
        self.assertEqual(app.stopped, 0)

        controller.shutdown()

    def test_start_is_ignored_while_stopping(self):
        app = StartStopApp(delay=0.25)
        controller, _results = self._controller(app)

        self.assertTrue(controller.request_start())
        self.assertTrue(controller.wait_idle(5))
        self.assertTrue(controller.request_stop())
        time.sleep(0.05)
        self.assertFalse(controller.request_start())  # busy transcribing

        self.assertTrue(controller.wait_idle(5))
        controller.shutdown()


if __name__ == "__main__":
    unittest.main()
