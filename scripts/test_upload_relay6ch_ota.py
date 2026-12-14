"""Exercise the uploader against a local HTTP receiver, including lost acknowledgements."""
import argparse
import hashlib
import hmac
from http.server import BaseHTTPRequestHandler, HTTPServer
import json
from pathlib import Path
import tempfile
import time
import threading
import unittest

import upload_relay6ch_ota as ota


def application(version="2.2.1", updater=True):
    image = bytearray(1024)
    image[0], image[12], image[23] = 0xe9, 9, 1
    image[32:36] = b'\x32\x54\xcd\xab'
    image[48:48+len(version)] = version.encode('ascii')
    image[80:96] = b'riscrte_relay6ch'
    if updater:
        markers = b'/api/ota\0X-OTA-HMAC\0relay6ch-ota-v1\n'
        image[300:300+len(markers)] = markers
    return image + hashlib.sha256(image).digest()


class UploaderTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        path = Path(tmp.name)
        self.device = 'relay6ch.30eda0d95f24'
        self.key = bytes(range(32))
        self.data = application()
        self.state = dict(protocol=1, device=self.device, version='2.2.0-usb', boot_id='a' * 32,
                          nonce='b' * 32, partition='factory', app_sha256='e' * 64, trial='factory', enrolled=True)
        self.accepted = False
        self.reject_headers = False
        self.reject_after_prefix = False
        self.drop_response = False
        self.confirm = True
        self.primer_bytes = None
        self.posts = 0
        test = self

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *args):
                pass

            def do_GET(self):
                self.send_response(200)
                self.end_headers()
                self.wfile.write(json.dumps(test.state).encode())

            def do_POST(self):
                test.posts += 1
                size = int(self.headers['Content-Length'])
                if test.reject_headers or test.reject_after_prefix:
                    if test.reject_after_prefix:
                        self.rfile.read(1)
                        # ESP-IDF dispatches this request after a first body byte. A
                        # refusal must be readable before more image bytes are sent.
                        time.sleep(.05)
                        self.connection.setblocking(False)
                        try:
                            extra = self.rfile.peek(1)
                        finally:
                            self.connection.setblocking(True)
                        test.primer_bytes = len(extra or b'') + 1
                    content = b'{"error":"physical_work_or_busy"}'
                    self.send_response(409)
                    self.send_header('Content-Length', str(len(content)))
                    self.end_headers()
                    self.wfile.write(content)
                    return
                body = self.rfile.read(size)
                digest = hashlib.sha256(body).hexdigest()
                content = f'relay6ch-ota-v1\n{test.device}\n{test.state["nonce"]}\n{size}\n{digest}\n'
                test.accepted = (self.path == '/api/ota' and body == test.data
                                 and self.headers['X-OTA-Nonce'] == test.state['nonce']
                                 and self.headers['X-OTA-SHA256'] == digest
                                 and hmac.compare_digest(self.headers['X-OTA-HMAC'],
                                                         hmac.new(test.key, content.encode(), 'sha256').hexdigest()))
                if test.accepted and test.confirm:
                    test.state.update(version='2.2.1', boot_id='c' * 32, partition='ota_0',
                                      app_sha256=body[-32:].hex(), trial='accepted')
                if not test.drop_response:
                    self.send_response(202 if test.accepted else 403)
                    self.end_headers()

        server = HTTPServer(('127.0.0.1', 0), Handler)
        self.addCleanup(server.server_close)
        thread = threading.Thread(target=server.serve_forever, kwargs={'poll_interval': .01}, daemon=True)
        thread.start()
        self.addCleanup(server.shutdown)
        self.args = argparse.Namespace(host='127.0.0.1', port=server.server_port, device=self.device, timeout=0,
                                       image=path / 'image', receipt=path / 'receipt', key_file=path / 'key',
                                       sha256=hashlib.sha256(self.data).hexdigest())
        self.args.image.write_bytes(self.data)
        self.args.key_file.write_bytes(self.key)

    def test_wireless_install_and_read_only_verification(self):
        self.assertTrue(ota.install(self.args))
        self.assertTrue(self.accepted)
        self.assertEqual(json.loads(self.args.receipt.read_text())['transfer'], 'accepted')
        with self.assertRaisesRegex(ValueError, 'already exists'):
            ota.install(self.args)
        self.assertTrue(ota.confirm(self.args.receipt, timeout=0))
        self.state.update(version='2.3.0', boot_id='d' * 32, partition='ota_1')
        self.assertFalse(ota.confirm(self.args.receipt, timeout=0))
        saved = json.loads(self.args.receipt.read_text())
        self.assertEqual(saved['verification'], 'pending')
        self.assertEqual(saved['confirmed_observation']['partition'], 'ota_0')
        self.assertEqual(self.posts, 1)

    def test_preserves_early_board_error_on_full_size_upload(self):
        # The board can close immediately with a final response before reading a body.
        image = bytes(self.data[:-32]) + bytes(1400000)
        self.data = image + hashlib.sha256(image).digest()
        self.args.image.write_bytes(self.data)
        self.args.sha256 = hashlib.sha256(self.data).hexdigest()
        self.reject_headers = True
        with self.assertRaisesRegex(ValueError, 'HTTP 409 .*physical_work_or_busy'):
            ota.install(self.args)
        receipt = json.loads(self.args.receipt.read_text())
        self.assertEqual(receipt['transfer'], 'rejected')
        self.assertEqual(receipt['device_error'], 'physical_work_or_busy')
        self.assertEqual(self.posts, 1)
        self.reject_headers = False
        self.reject_after_prefix = True
        self.args.receipt = self.args.receipt.with_name('partial-body')
        with self.assertRaisesRegex(ValueError, 'HTTP 409 .*physical_work_or_busy'):
            ota.install(self.args)
        self.assertEqual(self.posts, 2)
        self.assertEqual(self.primer_bytes, 1)

    def test_lost_response_after_activation(self):
        self.drop_response = True
        self.assertTrue(ota.install(self.args))
        self.assertEqual(json.loads(self.args.receipt.read_text())['transfer'], 'acknowledgement_unknown')
        self.assertEqual(self.posts, 1)

    def test_acknowledgement_without_boot_and_digest_is_insufficient(self):
        self.confirm = False
        self.assertFalse(ota.install(self.args))
        self.state.update(boot_id='c' * 32, version='2.2.1', partition='ota_0',
                          app_sha256=self.data[-32:].hex(), trial='pending')
        self.assertFalse(ota.confirm(self.args.receipt, timeout=0))
        self.state.update(trial='accepted', app_sha256='0' * 64)
        self.assertFalse(ota.confirm(self.args.receipt, timeout=0))
        self.state.update(app_sha256=self.data[-32:].hex(), partition='factory')
        self.assertFalse(ota.confirm(self.args.receipt, timeout=0))
        self.assertEqual(self.posts, 1)

    def test_cross_device_and_bad_image_fail_before_post(self):
        self.args.device = 'relay6ch.aaaaaaaaaaaa'
        with self.assertRaisesRegex(ValueError, 'identity'):
            ota.install(self.args)
        self.args.image.write_bytes(self.data[:-1] + b'x')
        with self.assertRaisesRegex(ValueError, 'Corrupt'):
            ota.install(self.args)
        self.assertFalse(self.args.receipt.exists())
        self.assertEqual(self.posts, 0)

    def test_factory_only_release_refused_before_network_write(self):
        legacy = application('2.1.0', updater=False)
        self.args.image.write_bytes(legacy)
        self.args.sha256 = hashlib.sha256(legacy).hexdigest()
        with self.assertRaisesRegex(ValueError, 'lacks.*OTA updater'):
            ota.install(self.args)
        self.assertEqual(self.posts, 0)
        self.assertFalse(self.args.receipt.exists())

    def test_unauthorized_image_keeps_rejected_receipt(self):
        self.args.key_file.write_bytes(b'x' * 32)
        with self.assertRaisesRegex(ValueError, 'HTTP 403'):
            ota.install(self.args)
        self.assertFalse(self.accepted)
        self.assertEqual(json.loads(self.args.receipt.read_text())['transfer'], 'rejected')


if __name__ == '__main__':
    unittest.main()
