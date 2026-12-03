#!/usr/bin/env python3
"""Install a digest-pinned relay application over Wi-Fi and verify the physical boot."""

import argparse
import contextlib
from datetime import datetime, timezone
import fcntl
import hashlib
import hmac
import http.client
import json
import os
from pathlib import Path
import re
import select
import socket
import sys
import tempfile
import time


PROTOCOL = 'relay6ch-ota/1'
PORT = 3233
SLOT_BYTES = 0x200000
DEVICE = re.compile(r'relay6ch\.[0-9a-f]{12}\Z')
HEX32 = re.compile(r'[0-9a-f]{32}\Z')
HEX64 = re.compile(r'[0-9a-f]{64}\Z')
STATE_FIELDS = ('device', 'version', 'boot_id', 'partition', 'app_sha256', 'trial', 'enrolled')


def image_info(data):
    if not 288 < len(data) <= SLOT_BYTES:
        raise ValueError('Relay application exceeds bounds or is incomplete')
    if (data[0] != 0xe9 or data[12:14] != b'\x09\x00' or data[23] != 1
            or data[32:36] != b'\x32\x54\xcd\xab'):
        raise ValueError('Expected a hash-appended ESP32-S3 application descriptor')
    if data[80:112].split(b'\0', 1)[0] != b'riscrte_relay6ch':
        raise ValueError('Application belongs to a different ESP project')
    version = data[48:80].split(b'\0', 1)[0].decode('ascii')
    if not version or hashlib.sha256(data[:-32]).digest() != data[-32:]:
        raise ValueError('Corrupt ESP32-S3 application image')
    # Factory-only relay releases share this project name, chip, and valid ESP digest.
    # Require the station updater URI and authentication strings from the receiver.
    markers = (b'/api/ota\0', b'X-OTA-HMAC\0', b'relay6ch-ota-v1\n')
    if any(data.find(marker, 0, len(data) - 32) < 0 for marker in markers):
        raise ValueError('Relay application lacks the authenticated station OTA updater')
    return {'version': version, 'app_sha256': data[-32:].hex(),
            'sha256': hashlib.sha256(data).hexdigest(), 'size_bytes': len(data)}


def authorization(key, device, nonce, size, sha256):
    if len(key) != 32 or key in (b'\xff' * 32, b'\x00' * 32):
        raise ValueError('Expected a private 32-byte device OTA key')
    body = f'relay6ch-ota-v1\n{device}\n{nonce}\n{size}\n{sha256}\n'.encode('ascii')
    return hmac.new(key, body, hashlib.sha256).hexdigest()


def exchange(host, port, method, *, body=None, headers=None, timeout=6):
    with contextlib.closing(http.client.HTTPConnection(host, port, timeout=timeout)) as connection:
        if body is None:
            connection.request(method, '/api/ota', headers=headers or {})
        else:
            send_until_response(connection, method, headers, body, timeout)
        response = connection.getresponse()
        data = response.read(4097)
        if len(data) > 4096:
            raise ValueError('Oversize OTA response')
        return response.status, data


def send_until_response(connection, method, headers, body, timeout):
    """Preserve a final HTTP reply even when the board refuses an unread upload."""
    deadline = time.monotonic() + timeout
    connection.putrequest(method, '/api/ota')
    for name, value in headers.items():
        connection.putheader(name, value)
    connection.endheaders()
    sock = connection.sock
    # The ESP HTTP server can wait for the first body byte before dispatch.
    # Give admission a chance to return its JSON denial before queuing the rest.
    sock.setsockopt(socket.SOL_SOCKET, socket.SO_SNDBUF, 16384)
    try:
        sock.sendall(memoryview(body)[:1])
    except (BrokenPipeError, ConnectionResetError):
        return
    readable, _, _ = select.select([sock], [], [], min(.25, max(0, deadline - time.monotonic())))
    if not readable:
        sock.setblocking(False)
        pending = memoryview(body)[1:]
        while pending:
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                raise TimeoutError('OTA upload deadline expired')
            readable, writable, _ = select.select([sock], [sock], [], remaining)
            if readable:
                break
            if writable:
                try:
                    count = sock.send(pending[:16384])
                except BlockingIOError:
                    continue
                except (BrokenPipeError, ConnectionResetError):
                    # A final response can already be queued on this same connection.
                    break
                if not count:
                    raise ConnectionError('OTA socket closed while sending')
                pending = pending[count:]
    remaining = deadline - time.monotonic()
    if remaining <= 0:
        raise TimeoutError('Timed out waiting for OTA response')
    sock.settimeout(remaining)


def status(host, port, device):
    code, data = exchange(host, port, 'GET')
    if code != 200:
        raise ValueError(f'OTA status returned HTTP {code}')
    state = json.loads(data)
    if (state.get('protocol') != 1 or state.get('device') != device or not DEVICE.fullmatch(device)
            or not HEX32.fullmatch(str(state.get('nonce')))
            or not HEX32.fullmatch(str(state.get('boot_id')))
            or not HEX64.fullmatch(str(state.get('app_sha256')))
            or state.get('partition') not in ('factory', 'ota_0', 'ota_1')
            or state.get('trial') not in ('factory', 'pending', 'accepted')
            or not isinstance(state.get('version'), str)):
        raise ValueError('Device identity or OTA status did not match')
    return state


def observe(state):
    return {k: state[k] for k in STATE_FIELDS}


def save(path, receipt, *, create=False):
    path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(mode='w', dir=path.parent, delete=False) as tmp:
        name = tmp.name
        try:
            json.dump(receipt, tmp, indent=2)
            tmp.write('\n')
            tmp.flush()
            os.fsync(tmp.fileno())
        except BaseException:
            os.unlink(name)
            raise
    try:
        if create:
            os.link(name, path)
        else:
            os.replace(name, path)
        fd = os.open(str(path.parent), os.O_RDONLY)
        try:
            os.fsync(fd)
        finally:
            os.close(fd)
    finally:
        if os.path.exists(name):
            os.unlink(name)


def confirm(path, timeout):
    receipt = json.loads(path.read_text())
    if receipt['format'] != PROTOCOL or not HEX64.fullmatch(receipt['image']['sha256']):
        raise ValueError('Invalid relay OTA receipt')
    deadline = time.monotonic() + timeout
    while True:
        try:
            state = status(receipt['host'], receipt['port'], receipt['device'])
            receipt['observation'] = observe(state)
            receipt.pop('last_error', None)
            complete = (state['boot_id'] != receipt['before']['boot_id']
                        and state['partition'] == receipt['next_partition']
                        and state['version'] == receipt['image']['version']
                        and state['app_sha256'] == receipt['image']['app_sha256']
                        and state['trial'] == 'accepted' and state['enrolled'] is True)
        except (OSError, http.client.HTTPException, ValueError, KeyError) as exc:
            receipt['last_error'] = str(exc)
            complete = False
        receipt['verification'] = 'confirmed' if complete else 'pending'
        receipt['checked_at'] = datetime.now(timezone.utc).isoformat()
        if complete and 'confirmed_observation' not in receipt:
            receipt['confirmed_observation'] = observe(state)
            receipt['confirmed_at'] = receipt['checked_at']
        save(path, receipt)
        if complete or time.monotonic() >= deadline:
            return complete
        time.sleep(min(2, max(0, deadline - time.monotonic())))


def install(args):
    data = args.image.read_bytes()
    image = image_info(data)
    if image['sha256'] != args.sha256:
        raise ValueError('Application SHA-256 differs from the expected release')
    if image['version'].endswith('-usb'):
        raise ValueError('Select the release application for the wireless update')
    if args.receipt.exists():
        raise ValueError('Receipt already exists; use verify to observe the previous attempt')
    before = status(args.host, args.port, args.device)
    if before['enrolled'] is not True or before['trial'] == 'pending':
        raise ValueError('Board must be enrolled and finished with its current trial')
    token = authorization(args.key_file.read_bytes(), args.device, before['nonce'], len(data), args.sha256)
    receipt = {'format': PROTOCOL, 'host': args.host, 'port': args.port, 'device': args.device,
               'started_at': datetime.now(timezone.utc).isoformat(),
               'before': observe(before), 'image': image, 'transfer': 'started', 'verification': 'pending',
               'next_partition': 'ota_1' if before['partition'] == 'ota_0' else 'ota_0'}
    save(args.receipt, receipt, create=True)
    try:
        code, response_body = exchange(args.host, args.port, 'POST', body=data, timeout=120, headers={
            'Content-Type': 'application/octet-stream', 'Content-Length': str(len(data)),
            'X-OTA-Nonce': before['nonce'], 'X-OTA-SHA256': args.sha256, 'X-OTA-HMAC': token})
    except (OSError, http.client.HTTPException, ValueError) as exc:
        receipt.update(transfer='acknowledgement_unknown', transfer_error=str(exc))
    else:
        receipt.update(transfer='accepted' if code == 202 else 'rejected', http_status=code)
        if code != 202:
            try:
                error = json.loads(response_body).get('error')
            except (ValueError, UnicodeError, AttributeError):
                error = None
            if isinstance(error, str) and re.fullmatch('[a-z0-9_]{1,96}', error):
                receipt['device_error'] = error
    save(args.receipt, receipt)
    if receipt['transfer'] == 'rejected':
        reason = receipt.get('device_error', 'no error detail')
        raise ValueError(f'Board rejected OTA with HTTP {code} ({reason}); see {args.receipt}')
    return confirm(args.receipt, args.timeout)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest='command', required=True)
    upload = commands.add_parser('install')
    upload.add_argument('host')
    upload.add_argument('--port', type=int, default=PORT)
    upload.add_argument('--device', required=True, help='Expected board identity, e.g. relay6ch.30eda0d95f24')
    upload.add_argument('--image', type=Path, required=True)
    upload.add_argument('--sha256', required=True)
    upload.add_argument('--key-file', type=Path, required=True)
    verify = commands.add_parser('verify', help='Read status without resending any firmware')
    for command in (upload, verify):
        command.add_argument('--receipt', type=Path, required=True)
        command.add_argument('--timeout', type=int, default=150, help='Seconds to observe postboot confirmation')
    args = parser.parse_args()
    args.receipt.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    lock = args.receipt.with_name(args.receipt.name + '.lock')
    try:
        with lock.open('a') as stream:
            fcntl.flock(stream, fcntl.LOCK_EX | fcntl.LOCK_NB)
            confirmed = install(args) if args.command == 'install' else confirm(args.receipt, args.timeout)
    except (OSError, ValueError, KeyError, http.client.HTTPException) as exc:
        parser.exit(1, f'{exc}\n')
    print(('Confirmed' if confirmed else 'Pending'), args.receipt)
    return 0 if confirmed else 3


if __name__ == '__main__':
    sys.exit(main())
