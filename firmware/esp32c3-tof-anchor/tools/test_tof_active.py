"""Exercise the real active coordinator with isolated host-I/O fixtures.

No production directories or devices are used. This test runs inside the same
image as the solver and verifies processing, native clock output and restart.
"""
import base64
import contextlib
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import math
import os
from pathlib import Path
import socket
import struct
import subprocess
import sys
import tempfile
import threading
import time
import unittest
from urllib.request import urlopen
from biomerte.host_io_client import PROTOCOL
from test_tof_baseline import Fixture, IDS, XYZ


class FixtureHost:
    host_id = "fixture-native-host"
    clock_id = "fixture-native-boot"
    offset = 900.
    token = "isolated-host-fixture-token-only"

    def __init__(self):
        self.stop = threading.Event()
        self.lock = threading.Lock()
        self.requests = []
        self.route_timeout = threading.Event()
        self.route_timeouts = 0
        self.delay_next_announcement = threading.Event()
        self.announcement_started = None
        self.ftm = dict(status="never_requested", target=None, busy=False, retiring=False)
        self.producer = Fixture()
        self.producer.sequence = 20
        self.started = time.monotonic()
        host = self

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *_):
                pass

            def auth(self):
                return self.headers.get("Authorization") == "Bearer " + host.token

            def reply(self, status, value):
                data = json.dumps(value, allow_nan=False).encode()
                self.send_response(status)
                self.send_header("Content-Length", str(len(data)))
                self.end_headers()
                self.wfile.write(data)

            def do_POST(self):
                if not self.auth():
                    return self.reply(401, {})
                if self.path != "/v1/host-io/call":
                    return self.reply(404, {})
                body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
                if body.get("protocol") != PROTOCOL:
                    return self.reply(400, {})
                operation, args = body["operation"], body["arguments"]
                if operation == "clock":
                    result = host.clock()
                elif operation == "routes.get":
                    if host.route_timeout.is_set():
                        host.route_timeouts += 1
                        # Outlast the fixture client deadline: exercise a real socket timeout.
                        host.stop.wait(4.5)
                        self.close_connection = True
                        return
                    result = dict(device_id=args["device_id"], host="192.0.2.20")
                elif operation == "routes.observe_anchor":
                    result = dict(device_id="ftm:" + args["bssid"],host=args["host"])
                elif operation in ("routes.list","routes.candidates"):
                    result = []
                elif operation == "anchors.send":
                    if host.delay_next_announcement.is_set():
                        host.delay_next_announcement.clear()
                        host.announcement_started = time.monotonic()
                        host.stop.wait(4.5)
                        self.close_connection = True
                        return
                    result = len(json.dumps(args["record"]).encode())
                elif operation == "health":
                    result = dict(host_id=host.host_id,anchors_active=True,device_commands_active=True)
                elif operation == "device.request":
                    if args["device_id"] != "fixture-front" or args["path"] != "/api/telemetry/ftm":
                        return self.reply(400, {})
                    payload = args["payload"]
                    if payload:
                        address = payload["address"].lower()
                        point = XYZ[IDS.index(address)]
                        distance = math.sqrt(sum((float(v)-1.)**2 for v in point))
                        with host.lock:
                            host.requests.append(dict(device_id=args["device_id"],payload=payload))
                            host.ftm = dict(status="success",target=address,distance_m=distance,
                                            age_ms=0,busy=False,retiring=False,channel=6)
                    result = dict(ok=True)
                else:
                    return self.reply(400, {})
                self.reply(200,dict(protocol=PROTOCOL,host_id=host.host_id,
                                    clock_id=host.clock_id,result=result))

            def do_GET(self):
                if not self.auth():
                    return self.reply(401, {})
                if self.path not in ("/v1/host-io/anchors","/v1/host-io/vision/live"):
                    return self.reply(404,{})
                self.send_response(200)
                self.send_header("Connection","close")
                self.end_headers()
                self.close_connection = True
                sequence = 0
                try:
                    while not host.stop.is_set():
                        if self.path.endswith("/anchors"):
                            for index,packet in enumerate(host.producer.packets()):
                                packet.update(channel=6,ftm_state="idle")
                                if index == 0:
                                    packet["ssid"] = "C3-TOF-fixture"
                                sequence += 1
                                item = dict(clock_id=host.clock_id,
                                    received_monotonic=time.monotonic()+host.offset,
                                    peer=["192.0.2."+str(index+1),7446],sequence=sequence,
                                    payload=base64.b64encode(json.dumps(packet).encode()).decode())
                                self.wfile.write(json.dumps(item).encode()+b"\n")
                        else:
                            stamp=time.monotonic()+host.offset
                            with host.lock:
                                ftm=dict(host.ftm)
                            metadata=dict(sensor_tick=True,sensor_delivery="websocket_push",
                                ranging_observation=dict(
                                    capture_host_monotonic_interval_s=[stamp-.01,stamp],
                                    boot_id="camera-fixture-boot",
                                    uptime_ms=int((time.monotonic()-host.started)*1000)+100,
                                    ftm=ftm,wifi=[]))
                            envelope=json.dumps(dict(metadata=metadata,clock=host.clock())).encode()
                            self.wfile.write(struct.pack("!II",len(envelope)+4,len(envelope))+envelope)
                        self.wfile.flush()
                        host.stop.wait(.1)
                except (OSError,ValueError):
                    pass

        self.server = ThreadingHTTPServer(("127.0.0.1",0), Handler)
        self.server.daemon_threads = True
        self.thread = threading.Thread(target=self.server.serve_forever,daemon=True)
        self.thread.start()

    def clock(self):
        return dict(host_id=self.host_id,clock_id=self.clock_id,
                    monotonic=time.monotonic()+self.offset,wall_time=time.time())

    def close(self):
        self.stop.set()
        self.server.shutdown()
        self.server.server_close()
        self.thread.join()


def free_port():
    with socket.socket() as sock:
        sock.bind(("127.0.0.1",0))
        return sock.getsockname()[1]


class ActiveCoordinatorTests(unittest.TestCase):
    def test_blocked_discovery_does_not_queue_old_announcements(self):
        from tof_discovery import ResponderPublisher

        started, release, stopping = threading.Event(), threading.Event(), threading.Event()
        messages = []
        class DelayedSocket:
            def sendto(self, payload, peer):
                messages.append((json.loads(payload)["ssid"], peer))
                started.set()
                release.wait(3)
                raise TimeoutError("fixture announcement timeout")

        publisher = ResponderPublisher(DelayedSocket(), 7446, stopping)
        anchor = dict(bssid=IDS[0], ssid="C3-TOF-original", channel=6,
                      ip="192.0.2.1", received_age_s=0.)
        solution = {"anchors": [anchor]}
        try:
            self.assertTrue(publisher.update(solution, 10.)["pending"])
            self.assertTrue(started.wait(2))
            anchor["ssid"] = "C3-TOF-superseded"
            for now in (15., 20., 25.):
                self.assertTrue(publisher.update(solution, now)["pending"])
            release.set()
            publisher.pending.result(timeout=2)
            last = publisher.update({"anchors": []}, 26.)
            self.assertEqual((last["sent"], last["errors"]), (0, 1))
            self.assertEqual(messages, [("C3-TOF-original", ("192.0.2.1", 7446))])
        finally:
            stopping.set()
            release.set()
            publisher.close()

    def test_route_and_announcement_timeouts_keep_solver_alive_and_recover_readiness(self):
        with tempfile.TemporaryDirectory() as name:
            root=Path(name);state=root/"tof";vision=root/"vision"
            state.mkdir();vision.mkdir()
            fixture=Fixture(state/"baseline.json")
            fixture.now=time.time()-80
            baseline=fixture.train()
            host=FixtureHost()
            host.route_timeout.set()
            try:
                token=root/"host.token";token.write_text(host.token);token.chmod(0o600)
                config=root/"host.json"
                config.write_text(json.dumps(dict(
                    url="http://127.0.0.1:"+str(host.server.server_port),
                    allow_local_http=True,host_id=host.host_id,token_file=str(token),
                    timeout_s=4)))
                port=free_port()
                command=[sys.executable,"-u",str(Path(__file__).with_name("tof_coordinator.py")),
                         "--camera","http://registered-camera","--camera-id","fixture-front",
                         "--state",str(state),"--vision-state",str(vision),
                         "--host-io-config",str(config),"--health-port",str(port)]
                process=subprocess.Popen(command,stdout=subprocess.PIPE,stderr=subprocess.STDOUT,
                                         text=True,env=dict(os.environ,PYTHONDONTWRITEBYTECODE="1"))
                try:
                    failed_updates=[]
                    failed_announcement=False
                    delay_scheduled=checked_during_send=False
                    deadline=time.monotonic()+27
                    while time.monotonic()<deadline:
                        if process.poll() is not None:
                            self.fail("Route timeout killed solver: "+process.stdout.read())
                        try:
                            latest=json.loads((state/"latest.json").read_text())
                            if latest.get("anchor_count")==5 and not delay_scheduled:
                                host.delay_next_announcement.set()
                                delay_scheduled=True
                            if (host.announcement_started is not None and not checked_during_send
                                    and time.monotonic()-host.announcement_started>=3.25):
                                # A real native-clock solver output must advance during the blocked POST.
                                self.assertLess(time.time()-latest["updated_at"], 2.5)
                                with urlopen("http://127.0.0.1:"+str(port)+"/healthz", timeout=1) as response:
                                    self.assertTrue(json.load(response)["live"])
                                checked_during_send=True
                            failed_announcement |= latest.get("responder_discovery", {}).get("errors", 0) > 0
                            if latest.get("camera_error")=="camera_route_unavailable":
                                self.assertEqual(latest["camera"],"http://registered-camera")
                                self.assertEqual(latest["baseline"]["frame_id"],baseline["frame_id"])
                                if not failed_updates or latest["updated_at"]!=failed_updates[-1]:
                                    failed_updates.append(latest["updated_at"])
                                if (len(failed_updates)>=5 and host.route_timeouts>=2
                                        and latest.get("anchor_count")==5 and failed_announcement
                                        and checked_during_send):
                                    break
                        except (OSError,ValueError):
                            pass
                        time.sleep(.05)
                    else:
                        self.fail("Solver did not checkpoint through repeated route timeouts")
                    self.assertGreaterEqual(host.route_timeouts,2)
                    # A route timeout exceeds the actual three-second liveness deadline.
                    self.assertLess(max(b-a for a,b in zip(failed_updates,failed_updates[1:])),3.)
                    with urlopen("http://127.0.0.1:"+str(port)+"/healthz",timeout=1) as response:
                        self.assertTrue(json.load(response)["live"])
                    with urlopen("http://127.0.0.1:"+str(port)+"/readyz",timeout=1) as response:
                        unavailable=json.load(response)
                    self.assertTrue(unavailable["ready"])
                    self.assertEqual(unavailable["robots"]["rover"]["state"], "degraded")
                    self.assertFalse(unavailable["camera_ok"])
                    host.route_timeout.clear()
                    deadline=time.monotonic()+15
                    while time.monotonic()<deadline:
                        if process.poll() is not None:
                            self.fail("Solver exited during route recovery: "+process.stdout.read())
                        try:
                            with urlopen("http://127.0.0.1:"+str(port)+"/readyz",timeout=1) as response:
                                recovered=json.load(response)
                            latest=json.loads((state/"latest.json").read_text())
                            if latest.get("camera")=="http://192.0.2.20":
                                break
                        except (OSError,ValueError):
                            pass
                        time.sleep(.05)
                    else:
                        self.fail("Readiness did not recover after route lookup recovered")
                    self.assertTrue(recovered["ready"])
                    self.assertIsNone(latest["camera_error"])
                    self.assertEqual(latest["baseline"]["frame_id"],baseline["frame_id"])
                    self.assertIsNone(process.poll())
                finally:
                    if process.poll() is None:process.terminate()
                    try:logs=process.communicate(timeout=10)[0]
                    except subprocess.TimeoutExpired:
                        process.kill();logs=process.communicate()[0]
                        self.fail("Fixture solver did not stop cleanly: "+logs)
                    self.assertEqual(process.returncode,0,logs)
            finally:
                host.close()

    def test_route_timeout_preserves_existing_pending_camera_error(self):
        from tof_coordinator import camera_metadata
        class UnavailableRoutes:
            def origin(self, *_):
                raise TimeoutError("fixture route timeout")
        metadata=camera_metadata("http://registered-camera","fixture-front",
                                 UnavailableRoutes(),"rover_ftm_pending")
        self.assertEqual(metadata,dict(camera="http://registered-camera",
                                       camera_error="rover_ftm_pending"))

    def test_actual_solver_process_consumes_streams_and_restarts_with_same_baseline(self):
        with tempfile.TemporaryDirectory() as name:
            root=Path(name);state=root/"tof";vision=root/"vision"
            state.mkdir();vision.mkdir()
            fixture=Fixture(state/"baseline.json")
            fixture.now=time.time()-80
            baseline=fixture.train()
            self.assertTrue(baseline["valid"])
            host=FixtureHost()
            try:
                token=root/"host.token";token.write_text(host.token);token.chmod(0o600)
                config=root/"host.json"
                config.write_text(json.dumps(dict(
                    url="http://127.0.0.1:"+str(host.server.server_port),
                    allow_local_http=True,host_id=host.host_id,token_file=str(token))))
                for restart in range(2):
                    port=free_port()
                    command=[sys.executable,"-u",str(Path(__file__).with_name("tof_coordinator.py")),
                        "--camera","http://registered-camera","--camera-id","fixture-front",
                        "--state",str(state),"--vision-state",str(vision),
                        "--host-io-config",str(config),"--health-port",str(port)]
                    process=subprocess.Popen(command,stdout=subprocess.PIPE,stderr=subprocess.STDOUT,
                                             text=True,env=dict(os.environ,PYTHONDONTWRITEBYTECODE="1"))
                    failure=None
                    try:
                        deadline=time.monotonic()+20
                        health=None
                        while time.monotonic()<deadline:
                            if process.poll() is not None:
                                self.fail("Active solver exited: "+process.stdout.read())
                            try:
                                with urlopen("http://127.0.0.1:"+str(port)+"/readyz",timeout=1) as response:
                                    health=json.load(response)
                                latest=json.loads((state/"latest.json").read_text())
                                if latest.get("anchor_count")==5 and latest.get("rover_ranges") and host.requests:
                                    break
                            except (OSError,ValueError):
                                pass
                            time.sleep(.1)
                        else:
                            self.fail("Actual solver did not produce a ready, populated solution")
                        self.assertEqual(health["phase"],"active")
                        self.assertTrue(health["ready"])
                        self.assertEqual(latest["baseline"]["frame_id"],baseline["frame_id"])
                        self.assertTrue(latest["baseline"]["valid"])
                        self.assertEqual(latest["transport_clock"]["host_id"],host.host_id)
                        self.assertEqual(latest["transport_clock"]["raw_range_epoch"],"native_host_monotonic")
                        self.assertEqual(latest["anchor_transport"]["registered"],5)
                        self.assertTrue(all(r["device_id"]=="fixture-front" for r in host.requests))
                        for row in latest["rover_ranges"]:
                            difference=row["observed"]-row["observed_local_monotonic_s"]
                            self.assertAlmostEqual(difference,host.offset,delta=.1)
                    finally:
                        if process.poll() is None:
                            process.terminate()
                        try:
                            logs=process.communicate(timeout=10)[0]
                        except subprocess.TimeoutExpired:
                            process.kill();logs=process.communicate()[0]
                            self.fail("Fixture solver did not stop cleanly: "+logs)
                        self.assertEqual(process.returncode,0,logs)
            finally:
                host.close()


if __name__=="__main__":unittest.main()
