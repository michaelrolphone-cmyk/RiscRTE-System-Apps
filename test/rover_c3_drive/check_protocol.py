"""Exercise the enrolled Rover host's placement handoff against the compiled STEP receiver.
Run with BIOMERTE_REPO pointing at BiomeRTE #301 or later, c++, and libcjson 1.x.
"""
import asyncio
import hashlib
import hmac
import ctypes.util
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

root = Path(__file__).resolve().parents[2]
board = root / "firmware/esp32c3-rover-drive"
repo = Path(os.environ["BIOMERTE_REPO"]).resolve()
sys.path[:0] = [str(repo), str(repo / "deploy/portable-services/source")]
from biomerte.rover import Rover
from bounded_drive_owner import CONTRACT, DriveOwner

class Protocol(unittest.IsolatedAsyncioTestCase):
    def test_signed_motion_readbacks_match_python_and_reject_invalid_challenges(self):
        with tempfile.TemporaryDirectory() as tmp:
            work = Path(tmp)
            sketch = (board / "SuperMiniStepPortal.ino").read_text()
            (work / "motion_read.inc").write_text(sketch[sketch.index("void hexBytes("):sketch.index("void showSocketStatus()")])
            subprocess.run(["c++", "-std=c++17", "-Wall", "-Werror", "-I", str(work),
                            str(Path(__file__).with_name("motion_read_native.cpp")), "-lcrypto", "-o", str(work/"reader")], check=True)
            key = hmac.digest(b"0123456789abcdef0123456789abcdef", b"rover-drive-state-key-v1", "sha256")
            def read(challenge, valid=True, busy=False):
                sig = hmac.new(key, ("read:"+challenge).encode(), hashlib.sha256).hexdigest() if valid else '0'*64
                result = subprocess.check_output([str(work/"reader"), challenge, "RoverState " + sig, str(int(busy))], text=True)
                code, body = result.split(maxsplit=1)
                return int(code), body
            challenge = "1800000080."+"1"*32
            code, body = read(challenge)
            self.assertEqual(code, 200)
            response = json.loads(body)
            self.assertEqual(response["motion_epoch"], 17)
            self.assertEqual(response["physical_mask"], 3)
            data = "\n".join(["drive-state-v1", challenge, response["resource"], response["boot_id"], "17", "3"])
            self.assertEqual(response["proof"], hmac.new(key, data.encode(), hashlib.sha256).hexdigest())
            self.assertEqual(read(challenge, valid=False)[0], 403)
            self.assertEqual(read(challenge, busy=True)[0], 503)
            self.assertEqual(read("1800000000."+"1"*32)[0], 403)

    def test_stream_only_gpio_reversal_expiry_and_disconnect(self):
        with tempfile.TemporaryDirectory() as tmp:
            work = Path(tmp)
            sketch = (board / "SuperMiniStepPortal.ino").read_text()
            state = sketch[sketch.index("bool outputFault ="):sketch.index("struct NetworkSettings")]
            (work / "drive_state.inc").write_text(state)
            neutral = sketch[sketch.index("void neutralSocket() {"):sketch.index("bool fenceSocket() {")]
            executor = sketch[sketch.index("bool commandSocket("):sketch.index("void loadNetwork(")]
            (work / "drive_executor.inc").write_text(neutral + executor)
            subprocess.run(["c++", "-std=c++17", "-Wall", "-Werror", "-I", str(board), "-I", str(work),
                            str(Path(__file__).with_name("output_native.cpp")), "-o", str(work/"outputs")], check=True)
            subprocess.run([str(work/"outputs")], check=True)

    def test_only_maintenance_http_is_served_on_station(self):
        with tempfile.TemporaryDirectory() as tmp:
            work = Path(tmp)
            sketch = (board / "SuperMiniStepPortal.ino").read_text()
            start = sketch[sketch.index("void startNetwork("):sketch.index("void setup()")]
            loop = sketch[sketch.index("void loop()"):]
            (work / "network.inc").write_text(start + loop)
            subprocess.run(["c++", "-std=c++17", "-Wall", "-Werror", "-I", str(board), "-I", str(work),
                            str(Path(__file__).with_name("network_native.cpp")), "-o", str(work/"network")], check=True)
            subprocess.run([str(work/"network")], check=True)

    async def test_open_supersede_disconnect_reboot_and_failed_persistence(self):
        with tempfile.TemporaryDirectory() as tmp:
            work = Path(tmp)
            # Use the production cJSON functions verbatim. The Arduino String and transport
            # are replaced only by std::string and a local duplex pipe.
            firmware = (board / "RoverSocket.cpp").read_text()
            helpers = firmware[firmware.index("using Json ="):firmware.index("bool asciiToken(")]
            wire = firmware[firmware.index("bool readBinding("):firmware.index("bool parseEndpoint(")]
            (work / "device_wire.inc").write_text(helpers + wire)
            library = ctypes.util.find_library("cjson")
            self.assertIsNotNone(library, "install libcjson to run this native protocol test")
            linker = library if os.path.isabs(library) else "-l:" + library
            subprocess.run(["c++","-std=c++17","-Wall","-Werror","-I",str(board),"-I",str(work),
                            str(Path(__file__).with_name("device_native.cpp")),linker,"-o",str(work/"device")],check=True)
            proc = await asyncio.create_subprocess_exec(str(work/"device"), stdin=asyncio.subprocess.PIPE,
                                                        stdout=asyncio.subprocess.PIPE)
            try:
                await self.verify(work, proc)
            finally:
                proc.stdin.close()
                self.assertEqual(await asyncio.wait_for(proc.wait(), 2), 0)

    async def verify(self, work, proc):
        resource = "stepper.c3.fixture"
        rover = Rover(None, {CONTRACT:resource})
        owner = DriveOwner(rover, work, "rover", resource, {"forward":1,"turn_left":3,"turn_right":6})
        binding = dict(authority="a"*64, epoch="b"*32, generation=7)
        desc = dict(binding, contract=CONTRACT, url="wss://fixture.invalid", attachment_credential="fixture")
        rover.descriptors[CONTRACT] = desc
        connected = asyncio.Event()
        sent = asyncio.Queue()
        idle = asyncio.Queue()

        class LocalLane:
            async def __aenter__(self):
                connected.set()
                return self
            async def __aexit__(self, *args):
                pass
            def __aiter__(self):
                return self
            async def __anext__(self):
                return await idle.get()
            async def send(self, frame):
                await sent.put(frame)

        async def board_exchange(frame):
            proc.stdin.write((frame+"\n").encode())
            await proc.stdin.drain()
            return json.loads(await asyncio.wait_for(proc.stdout.readline(), 1))

        old = dict(service_id="controller", boot_epoch="site-25", grant_generation=3)
        new = dict(old, boot_epoch="site-26", grant_generation=1)
        future = dict(new, grant_generation=2)
        async def command(mask,fence,challenge=None):
            if challenge:
                owner.pending = (fence,challenge,asyncio.Event())
            rover.desired(mask,250,custody=["test",1,fence],fence_challenge=challenge)
            frame = await asyncio.wait_for(sent.get(), 1)
            ack = await board_exchange(frame)
            owner.observe(ack)
            return ack

        with patch("websockets.asyncio.client.connect",return_value=LocalLane()):
            lane = asyncio.create_task(rover.lane(desc,"control"))
            try:
                await asyncio.wait_for(connected.wait(), 1)
                rover.desired(1,250)
                legacy_wire = await asyncio.wait_for(sent.get(),1)
                self.assertEqual((await board_exchange(legacy_wire))["commanded_mask"],1)
                self.assertFalse(await board_exchange(legacy_wire))
                self.assertFalse(await command(1,old))
                self.assertTrue((await command(0,old,"1"*24))["placement_fence_v1"])
                self.assertEqual(owner.prepared,old)
                rover.desired(1,250)
                self.assertFalse(await board_exchange(await asyncio.wait_for(sent.get(),1)))
                self.assertEqual((await command(1,old))["commanded_mask"],1)
                self.assertTrue((await command(0,new,"2"*24))["placement_fence_v1"])
                self.assertEqual(owner.prepared,new)
                self.assertFalse(await command(1,old))
                self.assertEqual((await command(2,new))["commanded_mask"],2)
                for event in ("RECONNECT","REBOOT"):
                    self.assertEqual(await board_exchange(event),{})
                    owner.detach()
                    self.assertFalse(await command(2,new))
                    self.assertNotIn("placement_fence_v1",await command(0,old,"3"*24))
                    self.assertIsNone(owner.prepared)
                    self.assertFalse(await command(1,old))
                    self.assertTrue((await command(0,new,"4"*24))["placement_fence_v1"])
                    self.assertEqual(owner.prepared,new)
                self.assertEqual(await board_exchange("FAIL_STORAGE"),{})
                self.assertNotIn("placement_fence_v1",await command(0,future,"5"*24))
                self.assertFalse(await command(1,future))
                self.assertFalse(await command(1,new))
            finally:
                lane.cancel()
                await asyncio.gather(lane,return_exceptions=True)

if __name__ == "__main__":
    unittest.main()
