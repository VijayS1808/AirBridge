#!/usr/bin/env python3
import io
import os
import shutil
import socket
import subprocess
import sys
import threading
import time
import webbrowser
from pathlib import Path
import qrcode
from zeroconf import Zeroconf, ServiceBrowser
from PySide6.QtCore import Qt, Signal, QObject, QTimer, QProcess
from PySide6.QtGui import QPixmap
from PySide6.QtWidgets import (QApplication, QMainWindow, QWidget, QVBoxLayout, QHBoxLayout, QLabel, QPushButton, QComboBox, QCheckBox, QTabWidget, QPlainTextEdit, QLineEdit, QFileDialog, QMessageBox, QInputDialog)
from core import endpoint, pairing_identity, devices, mirror_args
from relay import Relay


class Events(QObject):
    log = Signal(str)
    paired = Signal(str)
    refreshed = Signal(list)
    done = Signal()


def qr(label, value):
    data = io.BytesIO()
    qrcode.make(value).save(data, format='PNG')
    pix = QPixmap()
    pix.loadFromData(data.getvalue())
    label.setPixmap(pix.scaled(270, 270, Qt.KeepAspectRatio, Qt.FastTransformation))


class Window(QMainWindow):
    def __init__(self):
        super().__init__()
        self.setWindowTitle('AirBridge • Phone + Linux')
        self.resize(920, 820)
        self.events = Events()
        self.events.log.connect(self.log)
        self.events.refreshed.connect(self.set_devices)
        self.events.paired.connect(self.paired)
        self.events.done.connect(self.job_done)
        self.pending = False
        self.session = None
        self.relay = None
        self.zc = None
        self.browser = None
        self.pair_cancel = threading.Event()
        self.jobs = []
        root = QWidget(); self.setCentralWidget(root); layout = QVBoxLayout(root)
        title = QLabel('AirBridge'); title.setObjectName('title'); layout.addWidget(title)
        layout.addWidget(QLabel('Your phone. Your laptop. One workspace.'))
        tabs = QTabWidget(); layout.addWidget(tabs)
        phone = QWidget(); p = QVBoxLayout(phone); tabs.addTab(phone, 'Phone → Laptop')
        p.addWidget(QLabel('1  Pair once on the same Wi-Fi    •    2  Select phone    •    3  Start sharing'))
        self.phone_qr = QLabel('Generate a QR code to begin'); self.phone_qr.setAlignment(Qt.AlignCenter); p.addWidget(self.phone_qr)
        self.pair_label = QLabel('Android 11+: Developer options → Wireless debugging → Pair device with QR code')
        self.pair_label.setWordWrap(True); p.addWidget(self.pair_label)
        row = QHBoxLayout(); p.addLayout(row)
        self.button(row, 'Generate pairing QR', self.new_pair)
        self.button(row, 'Pair with code', self.code_pair)
        self.button(row, 'Connect by IP', self.connect_ip)
        row = QHBoxLayout(); p.addLayout(row)
        self.phones = QComboBox(); self.phones.setMinimumWidth(300); row.addWidget(self.phones)
        self.button(row, 'Refresh phones', self.refresh)
        self.quality = QComboBox(); self.quality.addItems(['Fast Wi-Fi','Balanced','High quality']); self.quality.setCurrentIndex(1); row.addWidget(self.quality)
        row = QHBoxLayout(); p.addLayout(row)
        self.audio = QCheckBox('Phone audio'); self.audio.setChecked(True); row.addWidget(self.audio)
        self.control = QCheckBox('Mouse + keyboard'); self.control.setChecked(True); row.addWidget(self.control)
        self.full = QCheckBox('Fullscreen'); row.addWidget(self.full)
        self.record = QCheckBox('Record to MKV'); row.addWidget(self.record)
        self.auto = QCheckBox('Start after QR pairing'); self.auto.setChecked(True); p.addWidget(self.auto)
        row = QHBoxLayout(); p.addLayout(row)
        self.start_button = self.button(row, '▶ Start sharing', self.start)
        self.button(row, '■ Stop sharing', self.stop)
        self.button(row, 'Screenshot', self.screenshot)
        self.button(row, 'Send file', self.send_file)
        p.addWidget(QLabel('In the mirror: Alt+F fullscreen • Alt+H Home • Alt+B Back • Alt+V paste clipboard'))
        laptop = QWidget(); l = QVBoxLayout(laptop); tabs.addTab(laptop, 'Laptop → Phone')
        notice = QLabel('Share a screen or window through your browser. Works with X11 and supported Wayland portals.\nView-only, one phone, no laptop audio. Use a trusted private Wi-Fi: QR signaling uses HTTP.'); notice.setWordWrap(True); l.addWidget(notice)
        self.ip = QLineEdit(self.lan_ip()); self.ip.setPlaceholderText('Laptop Wi-Fi IPv4 address'); l.addWidget(self.ip)
        self.viewer_qr = QLabel('Start a session to show the viewer QR'); self.viewer_qr.setAlignment(Qt.AlignCenter); l.addWidget(self.viewer_qr)
        self.viewer_link = QLineEdit(); self.viewer_link.setReadOnly(True); l.addWidget(self.viewer_link)
        row = QHBoxLayout(); l.addLayout(row)
        self.button(row, 'Start laptop sharing', self.laptop_start)
        self.button(row, 'Stop laptop sharing', self.laptop_stop)
        l.addWidget(QLabel('Choose the screen in the laptop browser, then scan with the phone camera and tap Connect.'))
        self.output = QPlainTextEdit(); self.output.setReadOnly(True); self.output.setMaximumHeight(145); self.output.setMaximumBlockCount(300); layout.addWidget(self.output)
        self.statusBar().showMessage('Ready • Sharing only starts when you request it')
        self.auto_pending = False
        self.timer = QTimer(self); self.timer.timeout.connect(self.refresh); self.timer.start(5000)
        self.pair_timer = QTimer(self); self.pair_timer.setSingleShot(True); self.pair_timer.timeout.connect(self.expire_pair)
        for command in ('adb','scrcpy'):
            if not shutil.which(command): self.log(f'Missing {command}. See README installation instructions.')
        self.refresh()

    def button(self, layout, text, action):
        b = QPushButton(text); b.clicked.connect(action); layout.addWidget(b); return b
    def log(self, text): self.output.appendPlainText(text); self.statusBar().showMessage(text.splitlines()[-1] if text else 'Ready')
    def job_done(self): self.pending = False
    def background(self, fn):
        def run():
            try: fn()
            except Exception as e: self.events.log.emit(str(e))
        thread = threading.Thread(target=run, daemon=True); self.jobs.append(thread); thread.start()
    @staticmethod
    def adb(args, timeout=25):
        result = subprocess.run(['adb', *args], capture_output=True, timeout=timeout)
        if result.returncode: raise RuntimeError(result.stderr.decode(errors='replace') or result.stdout.decode(errors='replace'))
        return result.stdout
    @staticmethod
    def lan_ip():
        try:
            with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
                s.connect(('192.0.2.1', 80)); return s.getsockname()[0]
        except OSError: return '192.168.1.2'
    def refresh(self):
        if self.pending or not shutil.which('adb'): return
        self.pending = True
        def work():
            try: self.events.refreshed.emit(devices(self.adb(['devices']).decode()))
            finally: self.events.done.emit()
        self.background(work)
    def set_devices(self, values):
        old = self.phones.currentText(); self.phones.clear(); self.phones.addItems(values)
        if old in values: self.phones.setCurrentText(old)
        # Never auto-share a different phone that was already connected.
        if self.auto_pending:
            new = [v for v in values if v.startswith(self.paired_ip + ':')]
            if len(new) == 1:
                self.phones.setCurrentText(new[0]); self.auto_pending = False; self.start()
    def expire_pair(self):
        self.cancel_pair(); self.phone_qr.clear(); self.phone_qr.setText('Pairing QR expired. Generate another.'); self.log('Pairing QR expired after two minutes.')
    def cancel_pair(self):
        self.pair_cancel.set()
        self.pair_timer.stop()
        if self.browser: self.browser.cancel(); self.browser = None
        if self.zc: self.zc.close(); self.zc = None
    def new_pair(self):
        self.cancel_pair(); self.auto_pending = False
        self.before_pair = [self.phones.itemText(i) for i in range(self.phones.count())]
        self.pair_cancel = threading.Event(); cancel = self.pair_cancel
        name, password, payload = pairing_identity(); qr(self.phone_qr, payload)
        self.log('Scan in Android Wireless debugging settings, not the normal camera. QR expires in 2 minutes.')
        seen = set(); lock = threading.Lock(); owner = self
        class Listener:
            def add_service(self, zc, typ, service):
                if service.split('.')[0] != name or cancel.is_set(): return
                with lock:
                    if service in seen: return
                    seen.add(service)
                def pair():
                    info = zc.get_service_info(typ, service, timeout=3000)
                    if not info or cancel.is_set(): return
                    addresses = [a for a in info.parsed_addresses() if ':' not in a]
                    if not addresses: raise RuntimeError('No IPv4 address discovered. Use pairing code.')
                    result = owner.adb(['pair', endpoint(f'{addresses[0]}:{info.port}'), password]).decode(errors='replace')
                    if cancel.is_set(): return
                    if 'Successfully paired' not in result: raise RuntimeError('Pairing failed. Generate a fresh QR or use pairing code.')
                    owner.events.log.emit('Phone paired successfully. Waiting for ADB to connect…'); owner.events.paired.emit(addresses[0])
                owner.background(pair)
            def update_service(self, zc, typ, service): self.add_service(zc, typ, service)
            def remove_service(self, *_): pass
        try:
            self.zc = Zeroconf(); self.browser = ServiceBrowser(self.zc, '_adb-tls-pairing._tcp.local.', Listener()); self.pair_timer.start(120000)
        except Exception as e: self.cancel_pair(); self.log(str(e))
    def paired(self, address):
        self.paired_ip = address
        self.cancel_pair(); self.phone_qr.clear(); self.phone_qr.setText('✓ Paired'); self.auto_pending = self.auto.isChecked(); self.refresh()
        self.log('If the phone does not appear, use Connect by IP with the main Wireless debugging IP:port.')
    def code_pair(self):
        address, ok = QInputDialog.getText(self, 'Pair phone', 'Pairing dialog IPv4:port (not the main connection port):')
        if not ok: return
        try: address = endpoint(address)
        except ValueError as e: return self.log(str(e))
        code, ok = QInputDialog.getText(self, 'Pairing code', 'Six-digit code shown on phone:')
        if not ok: return
        if not (len(code) == 6 and code.isascii() and code.isdigit()): return self.log('Enter the six-digit pairing code.')
        self.background(lambda: self.events.log.emit(self.adb(['pair', address, code]).decode(errors='replace')))
    def connect_ip(self):
        value, ok = QInputDialog.getText(self, 'Connect paired phone', 'Main Wireless debugging IPv4:port:')
        if not ok: return
        try: value = endpoint(value)
        except ValueError as e: return self.log(str(e))
        self.background(lambda: self.events.log.emit(self.adb(['connect', value]).decode(errors='replace')))
    def start(self):
        if self.session and self.session.state() != QProcess.NotRunning: return self.log('A mirror session is already running.')
        filename = None
        if self.record.isChecked():
            filename, _ = QFileDialog.getSaveFileName(self, 'Save recording', str(Path.home() / 'Videos' / f'AirBridge-{time.strftime("%Y%m%d-%H%M%S")}.mkv'), 'Matroska (*.mkv)')
            if not filename: return
            if not filename.endswith('.mkv'): filename += '.mkv'
        try: args = mirror_args(self.phones.currentText(), self.quality.currentText(), self.audio.isChecked(), self.control.isChecked(), self.full.isChecked(), filename)
        except ValueError as e: return self.log(str(e))
        self.session = QProcess(self); self.session.setProcessChannelMode(QProcess.MergedChannels)
        self.session.readyReadStandardOutput.connect(lambda: self.log(bytes(self.session.readAllStandardOutput()).decode(errors='replace').strip()))
        self.session.errorOccurred.connect(lambda _: self.log('Could not run scrcpy. Check installation and logs.'))
        self.session.finished.connect(lambda code, _: self.log(f'Mirror ended (exit {code}).'))
        self.session.start('scrcpy', args)
    def stop(self):
        self.auto_pending = False
        if self.session and self.session.state() != QProcess.NotRunning:
            self.session.terminate()
            process = self.session
            QTimer.singleShot(5000, lambda: process.kill() if process.state() != QProcess.NotRunning else None)
    def screenshot(self):
        serial = self.phones.currentText()
        if not serial: return self.log('Select a connected phone first.')
        filename, _ = QFileDialog.getSaveFileName(self, 'Save screenshot', str(Path.home() / 'Pictures' / 'AirBridge.png'), 'PNG (*.png)')
        if not filename: return
        def work():
            data = self.adb(['-s', serial, 'exec-out', 'screencap', '-p'])
            if not data.startswith(b'\x89PNG'): raise RuntimeError('Phone did not return a PNG screenshot.')
            Path(filename).write_bytes(data); self.events.log.emit('Screenshot saved.')
        self.background(work)
    def send_file(self):
        serial = self.phones.currentText()
        if not serial: return self.log('Select a connected phone first.')
        filename, _ = QFileDialog.getOpenFileName(self, 'Send file to phone Downloads')
        if filename: self.background(lambda: self.events.log.emit(self.adb(['-s', serial, 'push', filename, '/sdcard/Download/'], timeout=300).decode(errors='replace')))
    def laptop_start(self):
        import ipaddress
        try:
            address = ipaddress.IPv4Address(self.ip.text().strip())
            if address.is_unspecified or address.is_loopback or address.is_multicast: raise ValueError('Use the laptop Wi-Fi IPv4 address.')
            self.laptop_stop(); self.relay = Relay()
            url = f'http://{address}:{self.relay.port}/view#{self.relay.viewer}'
            self.viewer_link.setText(url); qr(self.viewer_qr, url)
            webbrowser.open(f'http://127.0.0.1:{self.relay.port}/host#{self.relay.admin}')
            self.log(f'Browser opened. Choose a screen. Allow TCP port {self.relay.port} on your private LAN if needed.')
        except Exception as e: self.log(str(e))
    def laptop_stop(self):
        if self.relay: self.relay.close(); self.relay = None
        self.viewer_link.clear(); self.viewer_qr.clear(); self.viewer_qr.setText('Session stopped.')
    def closeEvent(self, event):
        self.cancel_pair(); self.stop(); self.laptop_stop()
        if self.session and self.session.state() != QProcess.NotRunning:
            if not self.session.waitForFinished(3000): self.session.kill(); self.session.waitForFinished(1000)
        event.accept()


def main():
    app = QApplication(sys.argv)
    app.setStyleSheet('QWidget{font-family:Sans;font-size:13px;color:#17374e;background:#f2f9ff} QLabel#title{font-size:34px;font-weight:bold;color:#087dcd} QPushButton{background:#d7eeff;border:1px solid #a6d9ff;border-radius:9px;padding:10px} QPushButton:hover{background:#bfe4ff} QLineEdit,QComboBox,QPlainTextEdit{background:white;border:1px solid #c4deef;border-radius:6px;padding:7px} QTabWidget::pane{border:1px solid #c4deef} QTabBar::tab{padding:12px 22px} QTabBar::tab:selected{background:#d7eeff}')
    window = Window(); window.show(); sys.exit(app.exec())

if __name__ == '__main__': main()
