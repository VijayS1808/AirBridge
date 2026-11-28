"""AirBridge's HTTPS LAN protocol. No shell or arbitrary filesystem API."""
import datetime as dt
import hashlib
import json
import mimetypes
import os
from pathlib import Path
import re
import secrets
import ssl
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlencode, urlsplit, unquote
from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import rsa
from cryptography.x509.oid import NameOID

MAX_FILE = 4 * 1024**3
MAX_JSON = 65536


def safe_name(name):
    name = re.sub(r'[\x00-\x1f/\\]', '_', name).strip('. ')[:160]
    return name or 'file'


class State:
    def __init__(self, directory, notify=lambda kind, data: None):
        self.root = Path(directory)
        self.root.mkdir(parents=True, exist_ok=True, mode=0o700)
        self.received = self.root / 'Received'
        self.received.mkdir(exist_ok=True, mode=0o700)
        self.lock = threading.RLock()
        self.notify = notify
        self.files = {}
        self.clipboard = ''
        self.events = {}
        self.seq = 0
        self.session = secrets.token_hex(12)
        self.devices = {}
        self.last_seen = {}
        self.transfers = {}
        self.db = self.root / 'devices.json'
        if self.db.exists():
            self.devices = json.loads(self.db.read_text())
        self.rotate_pairing()
        self.cert, self.key, self.fingerprint = self.certificate()

    def certificate(self):
        cert, key = self.root / 'server.pem', self.root / 'server-key.pem'
        if not cert.exists() or not key.exists():
            private = rsa.generate_private_key(public_exponent=65537, key_size=2048)
            name = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, 'AirBridge local device')])
            now = dt.datetime.now(dt.timezone.utc)
            certificate = (x509.CertificateBuilder().subject_name(name).issuer_name(name)
                .public_key(private.public_key()).serial_number(x509.random_serial_number())
                .not_valid_before(now - dt.timedelta(minutes=5))
                .not_valid_after(now + dt.timedelta(days=3650)).sign(private, hashes.SHA256()))
            key.write_bytes(private.private_bytes(serialization.Encoding.PEM,
                serialization.PrivateFormat.PKCS8, serialization.NoEncryption()))
            key.chmod(0o600)
            cert.write_bytes(certificate.public_bytes(serialization.Encoding.PEM))
        certificate = x509.load_pem_x509_certificate(cert.read_bytes())
        return cert, key, certificate.fingerprint(hashes.SHA256()).hex()

    def persist(self):
        tmp = self.db.with_suffix('.tmp')
        tmp.write_text(json.dumps(self.devices))
        tmp.chmod(0o600)
        tmp.replace(self.db)

    def rotate_pairing(self):
        with self.lock:
            self.pair_code = secrets.token_urlsafe(24)
            self.pair_expires = time.time() + 300

    def pairing_uri(self, host, port):
        return 'airbridge://pair?' + urlencode(dict(host=host, port=port,
            pin=self.fingerprint, code=self.pair_code))

    def pair(self, code, name):
        with self.lock:
            if time.time() > self.pair_expires or not secrets.compare_digest(code, self.pair_code):
                raise ValueError('Pairing expired or invalid. Generate a new QR code on the PC.')
            token = secrets.token_urlsafe(32)
            device = secrets.token_hex(8)
            self.devices[device] = {'name': safe_name(name), 'hash': hashlib.sha256(token.encode()).hexdigest()}
            self.persist()
            self.rotate_pairing()
        self.notify('paired', device)
        return {'token': token, 'device': device}

    def authenticate(self, token):
        digest = hashlib.sha256(token.encode()).hexdigest()
        with self.lock:
            for device, data in self.devices.items():
                if secrets.compare_digest(digest, data['hash']):
                    self.last_seen[device] = time.time()
                    return device
        return None

    def revoke(self, device):
        with self.lock:
            self.devices.pop(device, None)
            self.events.pop(device, None)
            self.persist()

    def publish(self, path, source='PC', name=None):
        path = Path(path).resolve(strict=True)
        if not path.is_file():
            raise ValueError('Choose a regular file')
        ident = secrets.token_hex(12)
        with self.lock:
            self.files[ident] = {'path': str(path), 'name': name or path.name,
                'size': path.stat().st_size, 'source': source,
                'type': mimetypes.guess_type(name or path.name)[0] or 'application/octet-stream'}
        self.notify('files', ident)
        return ident

    def public_files(self):
        with self.lock:
            return [dict(id=k, **{a:b for a,b in v.items() if a != 'path'}) for k,v in self.files.items()]

    def send(self, device, kind, **data):
        with self.lock:
            if device not in self.devices:
                raise ValueError('Select a paired phone')
            self.seq += 1
            items = self.events.setdefault(device, [])
            items.append(dict(id=self.seq, kind=kind, **data))
            del items[:-100]


class Server(ThreadingHTTPServer):
    daemon_threads = True
    request_queue_size = 16
    def __init__(self, address, state):
        super().__init__(address, Handler)
        self.state = state
        self.slots = threading.BoundedSemaphore(12)
        context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
        context.minimum_version = ssl.TLSVersion.TLSv1_2
        context.load_cert_chain(state.cert, state.key)
        self.context = context

    def get_request(self):
        sock, addr = super().get_request()
        sock.settimeout(15)
        # Defer handshake to worker; a stalled client cannot block accept().
        return self.context.wrap_socket(sock, server_side=True, do_handshake_on_connect=False), addr

    def process_request(self, request, address):
        if not self.slots.acquire(blocking=False):
            request.close()
            return
        try:
            super().process_request(request, address)
        except Exception:
            self.slots.release()
            raise

    def process_request_thread(self, request, address):
        try:
            super().process_request_thread(request, address)
        finally:
            self.slots.release()


class Handler(BaseHTTPRequestHandler):
    server_version = 'AirBridge/0.1'
    def log_message(self, *_):
        pass  # Never log tokens, clipboard contents or filenames.

    def reply(self, status, payload):
        data = json.dumps(payload).encode()
        self.send_response(status)
        self.send_header('Content-Type', 'application/json')
        self.send_header('Content-Length', str(len(data)))
        self.send_header('Cache-Control', 'no-store')
        self.end_headers()
        self.wfile.write(data)

    def body(self):
        length = int(self.headers.get('Content-Length', '-1'))
        if not 0 <= length <= MAX_JSON:
            raise ValueError('Invalid JSON size')
        data = self.rfile.read(length)
        if len(data) != length:
            raise ValueError('Incomplete body')
        value = json.loads(data)
        if not isinstance(value, dict):
            raise ValueError('Expected an object')
        return value

    def do_GET(self):
        self.dispatch('GET')

    def do_POST(self):
        self.dispatch('POST')

    def dispatch(self, method):
        try:
            state = self.server.state
            url = urlsplit(self.path)
            if method == 'POST' and url.path == '/pair':
                body = self.body()
                return self.reply(200, state.pair(str(body.get('code', '')), str(body.get('name', 'Android'))))
            auth = self.headers.get('Authorization', '')
            device = state.authenticate(auth[7:]) if auth.startswith('Bearer ') else None
            if not device:
                return self.reply(401, {'error': 'Pair this device first'})
            if method == 'GET' and url.path == '/state':
                after = int(parse_qs(url.query).get('after', ['0'])[0])
                with state.lock:
                    events = [e for e in state.events.get(device, []) if e['id'] > after]
                return self.reply(200, {'files': state.public_files(), 'events': events, 'session': state.session})
            if method == 'GET' and url.path.startswith('/files/'):
                return self.download(url.path.split('/')[-1])
            if method == 'POST' and url.path == '/upload':
                return self.upload(device)
            if method == 'POST' and url.path == '/clipboard':
                value = str(self.body().get('text', ''))
                if len(value) > 16000:
                    raise ValueError('Text limit is 16,000 characters')
                with state.lock:
                    state.clipboard = value
                state.notify('clipboard', value)
                return self.reply(200, {'ok': True})
            if method == 'POST' and url.path == '/pc-control':
                data = self.body()
                if data.get('action') not in ['play', 'pause', 'play-pause', 'next', 'previous', 'volume-up', 'volume-down', 'play-file']:
                    raise ValueError('Unsupported control')
                if data['action'] == 'play-file' and data.get('file') not in state.files:
                    raise ValueError('File is not shared')
                state.notify('control', data)
                return self.reply(200, {'ok': True})
            return self.reply(404, {'error': 'Not found'})
        except (ValueError, KeyError, TypeError) as exc:
            self.reply(400, {'error': str(exc)})
        except (BrokenPipeError, ConnectionResetError, TimeoutError, ssl.SSLError):
            pass
        except OSError:
            self.reply(500, {'error': 'File or storage operation failed'})

    def upload(self, device):
        state = self.server.state
        length = int(self.headers.get('Content-Length', '-1'))
        if not 0 <= length <= MAX_FILE:
            return self.reply(413, {'error': 'Maximum file size is 4 GiB; Content-Length is required'})
        if self.headers.get('Transfer-Encoding'):
            raise ValueError('Chunked uploads are not supported')
        name = safe_name(unquote(self.headers.get('X-Filename', 'file')))
        key = secrets.token_hex(8)
        target = state.received / (key + '_' + name)
        partial = target.with_name(target.name + '.part')
        done = 0
        try:
            with partial.open('xb') as output:
                while done < length:
                    chunk = self.rfile.read(min(262144, length-done))
                    if not chunk:
                        raise ValueError('Interrupted upload')
                    output.write(chunk)
                    done += len(chunk)
                    with state.lock:
                        state.transfers[key] = f'{name}: {done * 100 // max(length, 1)}%'
            partial.replace(target)
            ident = state.publish(target, state.devices.get(device, {}).get('name', 'Phone'), name)
            self.reply(201, {'id': ident, 'name': name})
        finally:
            partial.unlink(missing_ok=True)
            with state.lock:
                state.transfers.pop(key, None)

    def download(self, ident):
        state = self.server.state
        with state.lock:
            item = state.files.get(ident)
        if not item:
            return self.reply(404, {'error': 'File no longer shared'})
        with open(item['path'], 'rb') as source:
            size = os.fstat(source.fileno()).st_size
            start, end, status = 0, size-1, 200
            value = self.headers.get('Range')
            if value:
                match = re.fullmatch(r'bytes=(\d+)-(\d*)', value)
                if not match:
                    return self.reply(416, {'error': 'Unsupported range'})
                start = int(match[1]); end = min(int(match[2]) if match[2] else size-1, size-1)
                if start >= size or end < start:
                    return self.reply(416, {'error': 'Range outside file'})
                status = 206
            self.send_response(status)
            self.send_header('Content-Type', item['type'])
            self.send_header('Content-Length', str(max(0, end-start+1)))
            self.send_header('Accept-Ranges', 'bytes')
            self.send_header('Cache-Control', 'no-store')
            if status == 206:
                self.send_header('Content-Range', f'bytes {start}-{end}/{size}')
            self.end_headers()
            source.seek(start)
            left = end-start+1
            while left > 0:
                chunk = source.read(min(262144, left))
                if not chunk:
                    break
                self.wfile.write(chunk)
                left -= len(chunk)
