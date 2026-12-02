#!/usr/bin/env python3
"""Fake GoPro HTTP server for testing gopro_control without cameras.

USB-style (plain HTTP):
    python3 test/mock_gopro.py --port 8081 --name cam1

COHN-style (HTTPS + Basic auth), with a self-signed cert for 127.0.0.1:
    openssl req -x509 -newkey rsa:2048 -nodes -days 30 -subj /CN=127.0.0.1 \
        -addext subjectAltName=IP:127.0.0.1 -keyout mock.key -out mock.crt
    python3 test/mock_gopro.py --port 8443 --name cam4 --https \
        --cert mock.crt --key mock.key --username gopro --password secret

Use --delay-ms to simulate a slow camera.
"""

import argparse
import base64
import json
import ssl
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlparse


class MockState:
    def __init__(self):
        self.lock = threading.Lock()
        self.encoding = False
        self.usb_control = False
        self.preset_group = 1000


def make_handler(args, state):
    expected_auth = None
    if args.username is not None:
        token = base64.b64encode(f'{args.username}:{args.password}'.encode()).decode()
        expected_auth = f'Basic {token}'

    class Handler(BaseHTTPRequestHandler):
        protocol_version = 'HTTP/1.1'  # keep-alive, like the camera

        def log_message(self, fmt, *a):  # concise timestamped log
            print(f'{time.time():.3f} [{args.name}] {fmt % a}', flush=True)

        def _reply(self, code=200, body=None):
            data = json.dumps(body if body is not None else {}).encode()
            self.send_response(code)
            self.send_header('Content-Type', 'application/json')
            self.send_header('Content-Length', str(len(data)))
            self.end_headers()
            self.wfile.write(data)

        def do_GET(self):  # noqa: N802
            if expected_auth and self.headers.get('Authorization') != expected_auth:
                return self._reply(401, {'error': 'unauthorized'})
            if args.delay_ms:
                time.sleep(args.delay_ms / 1000.0)

            url = urlparse(self.path)
            q = {k: v[0] for k, v in parse_qs(url.query).items()}
            p = url.path
            with state.lock:
                if p == '/gopro/camera/control/wired_usb':
                    state.usb_control = q.get('p') == '1'
                elif p == '/gopro/camera/shutter/start':
                    state.encoding = True
                elif p == '/gopro/camera/shutter/stop':
                    state.encoding = False
                elif p == '/gopro/camera/keep_alive':
                    pass
                elif p == '/gopro/camera/presets/set_group':
                    state.preset_group = int(q.get('id', state.preset_group))
                elif p == '/gopro/camera/set_date_time':
                    pass
                elif p == '/gopro/camera/state':
                    return self._reply(200, {
                        'status': {'8': 0, '10': int(state.encoding)},
                        'settings': {},
                    })
                elif p == '/gopro/camera/presets/get':
                    return self._reply(200, {'presetGroupArray': [
                        {'id': 1000, 'presetArray': []}]})
                else:
                    return self._reply(404, {'error': f'unknown path {p}'})
            return self._reply(200, {})

    return Handler


def main():
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('--host', default='127.0.0.1')
    ap.add_argument('--port', type=int, required=True)
    ap.add_argument('--name', default='mock')
    ap.add_argument('--https', action='store_true')
    ap.add_argument('--cert')
    ap.add_argument('--key')
    ap.add_argument('--username')
    ap.add_argument('--password')
    ap.add_argument('--delay-ms', type=float, default=0.0)
    args = ap.parse_args()

    server = ThreadingHTTPServer((args.host, args.port), make_handler(args, MockState()))
    if args.https:
        ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
        ctx.load_cert_chain(args.cert, args.key)
        server.socket = ctx.wrap_socket(server.socket, server_side=True)
    scheme = 'https' if args.https else 'http'
    print(f'[{args.name}] mock GoPro on {scheme}://{args.host}:{args.port}', flush=True)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass


if __name__ == '__main__':
    main()
