"""Keep real health HTTP responsive to slow and failed host clock exchange."""
import json
import threading
import time
import unittest
from types import SimpleNamespace
from urllib.error import HTTPError
from urllib.request import urlopen

from biomerte.host_io_client import ClockBounds
from tof_inertial import InertialNavigator, VisionFeed
from tof_host_io import RobotInputMonitor, RuntimeHealth, native_output_clock


class RuntimeHealthClockTests(unittest.TestCase):
    snapshot = {"rover_measurements": {"age_s": 0},
                "anchors": [{"received_age_s": 0}], "camera_error": None}
    nav = SimpleNamespace(feed_error=None)

    def test_http_health_remains_responsive_during_clock_exchange(self):
        entered, release, received = threading.Event(), threading.Event(), threading.Event()
        errors, responses = [], []
        health = RuntimeHealth(0)
        health.note(self.snapshot, self.nav)

        class SlowHost:
            def clock(self):
                entered.set()
                if not release.wait(5):
                    raise OSError("test clock exchange was not released")
                return SimpleNamespace(valid=True)

        def update():
            try:
                health.note(self.snapshot, self.nav, SlowHost())
            except Exception as exc:
                errors.append(exc)

        def request():
            try:
                try:
                    response = urlopen("http://127.0.0.1:" +
                        str(health.server.server_port) + "/healthz", timeout=4)
                except HTTPError as exc:
                    response = exc
                with response:
                    responses.append((response.status, json.load(response)))
            except Exception as exc:
                errors.append(exc)
            finally:
                received.set()

        updater = threading.Thread(target=update)
        reader = threading.Thread(target=request)
        try:
            updater.start()
            self.assertTrue(entered.wait(2), "clock exchange did not start")
            reader.start()
            responsive = received.wait(1)
        finally:
            release.set()
            updater.join(5)
            if reader.ident is not None:
                reader.join(5)
            health.close()
        self.assertTrue(responsive, "health HTTP waited for the host clock exchange")
        self.assertFalse(updater.is_alive())
        self.assertFalse(reader.is_alive())
        self.assertEqual(errors, [])
        self.assertIn(responses[0][0], (200, 503))
        self.assertIn("live", responses[0][1])

    def test_stale_rover_does_not_take_down_active_anchor_service(self):
        health = RuntimeHealth(None)
        health.note(dict(self.snapshot, rover_measurements={"age_s": 30}), self.nav)
        state = health.snapshot()
        self.assertTrue(state["ready"])
        self.assertEqual("degraded", state["robots"]["rover"]["state"])
        nav = SimpleNamespace(feed_error=None, vision_observed=time.monotonic())
        health.note(dict(self.snapshot, rover_measurements={}), nav)
        self.assertTrue(health.snapshot()["vision_fresh"])
        self.assertFalse(health.snapshot()["robots"]["rover"]["ranging_fresh"])
        health.note(dict(self.snapshot, anchors=[]), nav)
        self.assertFalse(health.snapshot()["ready"])

    def test_rover_camera_and_range_use_independent_payloads(self):
        nav = InertialNavigator()
        nav.survey_pose = None
        feed = VisionFeed(nav, "/unused/vision.sock")
        health = RuntimeHealth(None)
        now = time.monotonic()
        packet = dict(sensor_tick=True, image_available=True,
                      capture_host_monotonic_interval_s=[now - .1, now])
        for payload in (b"", b"truncated", b"\xff\xd8unfinished"):
            feed._consume(packet, payload)
            health.note(self.snapshot, nav)
            rover = health.snapshot()["robots"]["rover"]
            self.assertTrue(rover["ranging_fresh"])
            self.assertFalse(rover["vision_fresh"])
            self.assertEqual(rover["state"], "ready")
        jpeg = b"\xff\xd8test-frame\xff\xd9"
        feed._consume(dict(packet, capture_host_monotonic_interval_s=[now-10, now-9]), jpeg)
        health.note(dict(self.snapshot, rover_measurements={}), nav)
        self.assertEqual(health.snapshot()["robots"]["rover"]["state"], "degraded")
        feed._consume(packet, jpeg)
        health.note(dict(self.snapshot, rover_measurements={}), nav)
        self.assertTrue(health.snapshot()["robots"]["rover"]["vision_fresh"])
        self.assertFalse(health.snapshot()["robots"]["rover"]["ranging_fresh"])

    def test_additional_robot_fresh_capture_and_range_do_not_refresh_surveyed_rover(self):
        now = time.monotonic()
        health = RuntimeHealth(None)
        monitor = RobotInputMonitor("spider", None)
        health.observers["spider"] = monitor
        health.note(dict(self.snapshot, rover_measurements={}), self.nav)
        capture = dict(robot_id="spider", capture_host_monotonic_interval_s=[now-0.1, now])
        # Actuator or manifest traffic alone supplies neither a new frame nor a range.
        monitor.observe(capture)
        self.assertEqual("degraded", health.snapshot()["robots"]["spider"]["state"])
        lidar = dict(valid=True, observed_monotonic_us=1900000,
                     distance_mm=[701]*64, target_status=[5]*64)
        monitor.observe(dict(capture, capture_monotonic_us=2000000, lidar={"sensors":[lidar]}))
        state = health.snapshot()
        self.assertTrue(state["ready"])
        self.assertEqual("degraded", state["robots"]["rover"]["state"])
        self.assertTrue(state["robots"]["spider"]["lidar_fresh"])
        self.assertFalse(state["robots"]["spider"]["vision_fresh"])
        monitor.observe(dict(capture, image_available=True))
        self.assertTrue(health.snapshot()["robots"]["spider"]["vision_fresh"])
        self.assertEqual("degraded", monitor.snapshot(now+4)["state"])
        with self.assertRaises(ValueError):
            monitor.observe(dict(capture, robot_id="rover"))

    def test_failed_clock_is_unready_without_exiting_or_publishing_bad_time(self):
        now = time.monotonic()
        # The real clock policy rejects these bounds; retain its default limit.
        bounds = ClockBounds("host-boot", 0., .5, now, clock=lambda: now)

        class UnqualifiedHost:
            def clock(self):
                bounds._check()
                return bounds

        class UnavailableHost:
            def clock(self):
                raise OSError("host I/O unavailable")

        for host, error in ((UnqualifiedHost(), ValueError), (UnavailableHost(), OSError)):
            with self.subTest(host=type(host).__name__):
                health = RuntimeHealth(None)
                health.note(self.snapshot, self.nav)
                self.assertTrue(health.snapshot()["ready"])
                health.note(self.snapshot, self.nav, host)
                state = health.snapshot()
                self.assertTrue(state["live"])
                self.assertFalse(state["ready"])
                self.assertFalse(state["clock_qualified"])
                with self.assertRaises(error):
                    native_output_clock({"rover_ranges": [{"observed": 1.}]}, host)
                health.note(self.snapshot, self.nav)
                self.assertTrue(health.snapshot()["ready"])


if __name__ == "__main__":
    unittest.main()
