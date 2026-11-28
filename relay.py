"""LAN-only signaling. Screen media travels over WebRTC, not this HTTP server."""
import json
import secrets
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path


class Relay:
    def __init__(self, bind='0.0.0.0', port=0):
        self.admin = secrets.token_urlsafe(32)
        self.viewer = secrets.token_urlsafe(32)
        self.offer = None
        self.answer = None
        self.lock = threading.Lock()
        owner = self

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *_): pass
            def reply(self, status, body=b'', mime='application/json'):
                self.send_response(status)
                self.send_header('Content-Type', mime)
                self.send_header('Content-Length', str(len(body)))
                self.send_header('Cache-Control', 'no-store')
                self.send_header('Referrer-Policy', 'no-referrer')
                self.send_header('X-Content-Type-Options', 'nosniff')
                self.end_headers()
                self.wfile.write(body)
            def role(self):
                token = self.headers.get('Authorization', '').removeprefix('Bearer ')
                if secrets.compare_digest(token, owner.admin) and self.client_address[0] == '127.0.0.1': return 'host'
                if secrets.compare_digest(token, owner.viewer): return 'view'
                return None
            def do_GET(self):
                if self.path in ('/host', '/view'):
                    return self.reply(200, (Path(__file__).parent / 'screen.html').read_bytes(), 'text/html; charset=utf-8')
                role = self.role()
                if not role: return self.reply(403)
                with owner.lock:
                    if self.path == '/api/state': data = {'alive': True}
                    elif self.path == '/api/offer' and role == 'view': data = owner.offer
                    elif self.path == '/api/answer' and role == 'host': data = owner.answer
                    else: return self.reply(404)
                self.reply(200, json.dumps(data).encode())
            def do_POST(self):
                role = self.role()
                if not role: return self.reply(403)
                try:
                    length = int(self.headers.get('Content-Length', '0'))
                    if not 0 < length <= 100000: return self.reply(413)
                    data = json.loads(self.rfile.read(length))
                except (ValueError, json.JSONDecodeError): return self.reply(400)
                with owner.lock:
                    if self.path == '/api/reset' and role == 'host':
                        owner.offer = owner.answer = None
                    elif self.path == '/api/offer' and role == 'host':
                        if not isinstance(data, dict) or data.get('type') != 'offer' or not isinstance(data.get('sdp'), str): return self.reply(400)
                        owner.offer = data
                        owner.answer = None
                    elif self.path == '/api/answer' and role == 'view':
                        if owner.offer is None: return self.reply(409)
                        if owner.answer is not None: return self.reply(409)
                        if not isinstance(data, dict) or data.get('type') != 'answer' or not isinstance(data.get('sdp'), str): return self.reply(400)
                        owner.answer = data
                    else: return self.reply(404)
                self.reply(200, b'{}')
        self.server = ThreadingHTTPServer((bind, port), Handler)
        self.server.daemon_threads = True
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()

    @property
    def port(self): return self.server.server_port

    def close(self):
        self.server.shutdown()
        self.server.server_close()
