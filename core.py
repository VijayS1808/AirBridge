"""Command construction and QR pairing protocol; no shell interpolation."""
import ipaddress
import re
import secrets


def endpoint(value):
    host, sep, port = value.strip().rpartition(':')
    if not sep or not port.isdigit() or not 1 <= int(port) <= 65535:
        raise ValueError('Enter the phone IPv4 address and port, e.g. 192.168.1.10:37123')
    ipaddress.IPv4Address(host)
    return f'{host}:{int(port)}'


def pairing_identity():
    name = 'studio-' + secrets.token_hex(6)
    password = ''.join(str(secrets.randbelow(10)) for _ in range(10))
    return name, password, f'WIFI:T:ADB;S:{name};P:{password};;'


def devices(output):
    result = []
    for line in output.splitlines()[1:]:
        fields = line.split()
        if len(fields) >= 2 and fields[1] == 'device':
            result.append(fields[0])
    return result


def mirror_args(serial, quality, audio=True, control=True, fullscreen=False, record=None):
    if not serial or serial.startswith('-') or re.search(r'\s', serial):
        raise ValueError('Select a connected phone first')
    size, rate, fps = {'Fast Wi-Fi': (1024, '4M', 30), 'Balanced': (1600, '8M', 60), 'High quality': (1920, '12M', 60)}[quality]
    args = ['--serial', serial, '--window-title', 'AirBridge · Android', '--max-size', str(size), '--video-bit-rate', rate, '--max-fps', str(fps)]
    if not audio: args.append('--no-audio')
    if not control: args.append('--no-control')
    if fullscreen: args.append('--fullscreen')
    if record: args += ['--record', record]
    return args
