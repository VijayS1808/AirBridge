import io
import ipaddress
import os
from pathlib import Path
import re
import socket
import sys
import threading
import time
import qrcode
from PySide6.QtCore import Qt, QTimer, Signal, QObject, QProcess, QUrl
from PySide6.QtGui import QPixmap, QDesktopServices, QIcon
from PySide6.QtWidgets import (QApplication, QMainWindow, QWidget, QVBoxLayout,
    QHBoxLayout, QLabel, QPushButton, QLineEdit, QTextEdit, QComboBox, QListWidget,
    QListWidgetItem, QFileDialog, QMessageBox, QTabWidget, QInputDialog, QSlider,
    QFrame, QScrollArea)
from PySide6.QtMultimedia import QMediaPlayer, QAudioOutput
from PySide6.QtMultimediaWidgets import QVideoWidget
from core import State, Server

STYLE = '''
QMainWindow, QWidget {font-family: 'Noto Sans', 'DejaVu Sans'; font-size:14px; color:#24445e;}
QMainWindow {background:qlineargradient(x1:0,y1:0,x2:1,y2:1,stop:0 #f8fcff,stop:0.6 #e5f3ff,stop:1 #edf0ff);}
QWidget#page {background:#ffffff;}
QScrollArea {background:#ffffff;border:0;}
QTabWidget::pane {background:rgba(255,255,255,220);border:1px solid #d7e8f7;border-radius:18px; padding:15px;}
QTabBar::tab {padding:13px 20px;margin:3px;background:#e6f0f9;border-radius:9px;}
QTabBar::tab:selected {background:#ffffff;color:#1672d4;}
QPushButton {background:#e5f2ff;border:1px solid #c7e1fb;border-radius:10px;padding:11px 17px;}
QPushButton:hover {background:#d0e8ff;border-color:#82bbf2;}
QPushButton:pressed {background:#b7daf9;}
QPushButton#primary {background:qlineargradient(x1:0,y1:0,x2:1,y2:1,stop:0 #43a9ff,stop:1 #4e7cec);color:white;border:0;}
QLineEdit,QTextEdit,QListWidget,QComboBox {background:white;border:1px solid #d5e5f2;border-radius:9px;padding:9px;selection-background-color:#d6eaff;}
QLabel#title {font-size:32px;font-weight:700;color:#176cbd;}
QLabel#heading {font-size:21px;font-weight:600;}
QLabel#muted {color:#6c8398;}
QSlider::groove:horizontal {height:6px;background:#d7e8f5;border-radius:3px;}
QSlider::handle:horizontal {background:#479aef;width:15px;margin:-5px 0;border-radius:7px;}
'''

class Bridge(QObject):
    event = Signal(str, object)


def row(*items):
    layout = QHBoxLayout()
    for item in items:
        layout.addWidget(item)
    return layout


def label(text, kind=None):
    obj = QLabel(text)
    obj.setWordWrap(True)
    if kind: obj.setObjectName(kind)
    return obj


def button(text, callback, primary=False):
    obj = QPushButton(text)
    obj.clicked.connect(callback)
    if primary: obj.setObjectName('primary')
    return obj


def local_ip():
    # UDP connect chooses an interface; no packet is sent.
    try:
        sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        sock.connect(('192.0.2.1', 1))
        address = sock.getsockname()[0]
        sock.close()
        return address
    except OSError:
        return '127.0.0.1'


class Window(QMainWindow):
    def __init__(self):
        super().__init__()
        self.setWindowTitle('AirBridge • Your devices, together')
        self.resize(1080, 820)
        self.bridge = Bridge()
        self.bridge.event.connect(self.on_event)
        root = Path(os.environ.get('XDG_DATA_HOME', str(Path.home()/'.local/share'))) / 'airbridge'
        self.state = State(root, self.bridge.event.emit)
        self.server = Server(('0.0.0.0', 47832), self.state)
        threading.Thread(target=self.server.serve_forever, daemon=True).start()
        self.processes = []
        self.cast_process = None
        self.player = QMediaPlayer(self)
        self.audio = QAudioOutput(self)
        self.audio.setVolume(0.7)
        self.player.setAudioOutput(self.audio)
        self.player.errorOccurred.connect(lambda *_: self.status.setText('Playback: ' + self.player.errorString()))
        main = QWidget(); outer = QVBoxLayout(main); outer.setContentsMargins(28,24,28,24); outer.setSpacing(14)
        outer.addWidget(label('☁  AirBridge', 'title'))
        outer.addWidget(label('Your phone. Your computer. One local connection.', 'muted'))
        self.devices = QComboBox()
        outer.addLayout(row(label('Connected space'), self.devices,
            button('Revoke phone', self.revoke)))
        self.tabs = QTabWidget(); outer.addWidget(self.tabs, 1)
        self.build_pair(); self.build_files(); self.build_clipboard(); self.build_media(); self.build_cast()
        self.status = label('Ready • HTTPS on port 47832 • Pair a phone to start', 'muted')
        outer.addWidget(self.status)
        self.setCentralWidget(main)
        self.timer = QTimer(self); self.timer.timeout.connect(self.refresh); self.timer.start(1500)
        self.refresh(); self.refresh_qr()

    def page(self, title):
        pane = QWidget(); pane.setObjectName("page"); layout = QVBoxLayout(pane); layout.setSpacing(14)
        scroll = QScrollArea(); scroll.setWidgetResizable(True); scroll.setFrameShape(QFrame.NoFrame); scroll.setWidget(pane)
        icons = [('#10a6a6','M8 14l6 -6 M9 7l2 -2a4 4 0 0 1 6 6l-2 2 M7 9l-2 2a4 4 0 0 0 6 6l2 -2'),
            ('#e6a126','M3 7h7l2 2h9v11H3z M3 7V4h7l2 3'),
            ('#9a69df','M8 5H5v16h14V5h-3 M8 3h8v5H8z M8 12h8 M8 16h6'),
            ('#e66592','M4 4h16v16H4z M10 8l6 4 -6 4z'),
            ('#428cf1','M6 2h12v20H6z M10 18h4')]
        color, path = icons[self.tabs.count()]
        svg = f'<svg xmlns="http://www.w3.org/2000/svg" width="24" height="24" viewBox="0 0 24 24"><path d="{path}" fill="none" stroke="{color}" stroke-width="2" stroke-linejoin="round" stroke-linecap="round"/></svg>'
        pixmap=QPixmap(); pixmap.loadFromData(svg.encode(), 'SVG')
        self.tabs.addTab(scroll, QIcon(pixmap), title.split(' ',1)[-1])
        return layout

    def build_pair(self):
        page = self.page('🔗 Pair')
        page.addWidget(label('Bring your devices together', 'heading'))
        page.addWidget(label('Open AirBridge on Android and scan this QR. Both devices must use the same Wi-Fi. Each code expires after 5 minutes and works once.', 'muted'))
        self.host = QLineEdit(local_ip()); self.host.setPlaceholderText('PC Wi-Fi IPv4 address')
        page.addLayout(row(label('PC Wi-Fi IP'), self.host, button('New pairing code', self.new_pair)))
        self.qr = QLabel(); self.qr.setAlignment(Qt.AlignCenter); page.addWidget(self.qr)
        self.uri = QLineEdit(); self.uri.setReadOnly(True)
        page.addWidget(self.uri)
        page.addWidget(button('Copy pairing link', lambda: QApplication.clipboard().setText(self.uri.text())))
        page.addWidget(label('Only scan a QR shown on your own PC. It includes the certificate fingerprint and one-time pairing secret. All paired phones can access the files you share here.', 'muted'))
        page.addStretch()

    def new_pair(self):
        try: ipaddress.IPv4Address(self.host.text().strip())
        except ValueError:
            return self.error('Enter your PC Wi-Fi IPv4 address, for example 192.168.1.10.')
        self.state.rotate_pairing(); self.refresh_qr()

    def refresh_qr(self):
        uri = self.state.pairing_uri(self.host.text().strip(), self.server.server_port)
        self.uri.setText(uri); self.uri.setCursorPosition(0)
        output = io.BytesIO(); qrcode.make(uri).save(output, format='PNG')
        pix = QPixmap(); pix.loadFromData(output.getvalue())
        self.qr.setPixmap(pix.scaled(280,280,Qt.KeepAspectRatio,Qt.SmoothTransformation))

    def build_files(self):
        page = self.page('📂 Files')
        page.addWidget(label('A shared shelf for your devices', 'heading'))
        page.addLayout(row(button('+ Share PC files', self.add_files, True),
            button('Open received folder', lambda: QDesktopServices.openUrl(QUrl.fromLocalFile(str(self.state.received))))))
        self.file_list = QListWidget(); page.addWidget(self.file_list,1)
        page.addLayout(row(button('Play on PC', self.play_selected), button('Play on phone', self.send_selected), button('Stop sharing', self.unshare)))
        page.addWidget(label('Only selected files are shared. Stop sharing removes network access without deleting your file. Received files stay in the Received folder. Maximum upload: 4 GiB.', 'muted'))
        self.transfer_status = label('No transfer in progress', 'muted'); page.addWidget(self.transfer_status)

    def selected_file(self):
        item = self.file_list.currentItem()
        if not item: raise ValueError('Select a shared file first')
        return item.data(Qt.UserRole)

    def add_files(self):
        paths, _ = QFileDialog.getOpenFileNames(self, 'Share files with paired devices')
        for path in paths:
            try: self.state.publish(path)
            except (OSError,ValueError) as exc: self.error(str(exc))
        self.refresh_files()

    def refresh_files(self):
        current = self.file_list.currentItem()
        selected = current.data(Qt.UserRole) if current else None
        self.file_list.clear()
        for item in self.state.public_files():
            entry = QListWidgetItem(f"{item['name']}   •   {item['size']/1024/1024:.1f} MB   •   {item['source']}")
            entry.setData(Qt.UserRole, item['id']); self.file_list.addItem(entry)
            if item['id'] == selected: self.file_list.setCurrentItem(entry)

    def unshare(self):
        try:
            key = self.selected_file()
            with self.state.lock: self.state.files.pop(key, None)
            self.refresh_files()
        except ValueError as exc: self.error(str(exc))

    def play_selected(self):
        try: self.play_file(self.selected_file())
        except ValueError as exc: self.error(str(exc))

    def send_selected(self):
        try: self.send('play-file', file=self.selected_file())
        except ValueError as exc: self.error(str(exc))

    def build_clipboard(self):
        page = self.page('📋 Clipboard')
        page.addWidget(label('Send a thought, a command or a link', 'heading'))
        self.clip = QTextEdit(); self.clip.setPlaceholderText('Type or paste text to send…'); page.addWidget(self.clip)
        page.addLayout(row(button('Paste PC clipboard', lambda: self.clip.setPlainText(QApplication.clipboard().text())),
            button('Send to phone', lambda: self.send('clipboard', text=self.clip.toPlainText()[:16000]), True)))
        page.addWidget(label('Received from phone', 'heading'))
        self.incoming = QTextEdit(); self.incoming.setReadOnly(True); page.addWidget(self.incoming)
        page.addWidget(button('Copy received text', lambda: QApplication.clipboard().setText(self.incoming.toPlainText())))
        page.addWidget(label('Clipboard sharing is manual. Received text never replaces your clipboard without a click.', 'muted'))

    def build_media(self):
        page = self.page('🎬 Media')
        page.addWidget(label('Play here. Control from there.', 'heading'))
        self.video = QVideoWidget(); self.video.setMinimumHeight(260)
        self.player.setVideoOutput(self.video); page.addWidget(self.video, 1)
        self.seek = QSlider(Qt.Horizontal)
        self.player.durationChanged.connect(lambda n: self.seek.setRange(0,n))
        self.player.positionChanged.connect(lambda n: self.seek.setValue(n) if not self.seek.isSliderDown() else None)
        self.seek.sliderReleased.connect(lambda: self.player.setPosition(self.seek.value())); page.addWidget(self.seek)
        page.addLayout(row(button('▶ Play PC', self.player.play), button('⏸ Pause PC', self.player.pause), button('■ Stop PC', self.player.stop)))
        page.addWidget(label('Phone playback controls', 'heading'))
        page.addLayout(row(*[button(title, lambda checked=False,a=action:self.send('control', action=a)) for title,action in
            [('⏮ Previous','previous'),('▶ Play','play'),('⏸ Pause','pause'),('⏭ Next','next'),('− Volume','volume-down'),('+ Volume','volume-up')]]))
        page.addWidget(label('The phone app must be open for these controls. Enable its Media access option to control other Android music apps. PC controls from the phone use this player, or playerctl when no file is open.', 'muted'))
        page.addWidget(button('Close PC file / use system player', lambda:self.player.setSource(QUrl())))

    def build_cast(self):
        page = self.page('📱 Cast')
        page.addWidget(label('Android screen + sound on your PC', 'heading'))
        page.addWidget(label('Enable Developer options → Wireless debugging on Android. First pair using the pairing port and code. Then connect using the main Wireless debugging IP and port (a different port).', 'muted'))
        self.adb_pair = QLineEdit(); self.adb_pair.setPlaceholderText('Phone pairing address, e.g. 192.168.1.20:37123')
        page.addLayout(row(self.adb_pair, button('Pair ADB', self.pair_adb)))
        self.adb_address = QLineEdit(); self.adb_address.setPlaceholderText('Phone connection address, e.g. 192.168.1.20:39555')
        page.addLayout(row(self.adb_address, button('Connect Wi-Fi', self.connect_adb)))
        self.serial = QComboBox(); page.addLayout(row(self.serial, button('Refresh ADB devices', self.adb_devices)))
        page.addLayout(row(button('Start screen + audio',lambda:self.cast(False),True), button('Audio only',lambda:self.cast(True)),button('Stop casting',self.stop_cast)))
        self.log = QTextEdit(); self.log.setReadOnly(True); page.addWidget(self.log,1)
        page.addWidget(label('Casting opens a scrcpy window with mouse and keyboard control. It requires scrcpy 2+ for audio and Android 11+. DRM-protected apps may block capture. Stop casting and turn off Wireless debugging when finished.', 'muted'))

    def endpoint(self, field):
        value = field.text().strip()
        host,port = value.rsplit(':',1)
        ipaddress.IPv4Address(host)
        if not 1 <= int(port) <= 65535: raise ValueError('Invalid port')
        return value

    def run_process(self, program, args, done=None, secret=None):
        proc = QProcess(self); self.processes.append(proc)
        output = []
        def read():
            text = bytes(proc.readAllStandardOutput()).decode(errors='replace') + bytes(proc.readAllStandardError()).decode(errors='replace')
            if secret: text=text.replace(secret, '******')
            output.append(text); self.log.insertPlainText(text)
        proc.readyReadStandardOutput.connect(read); proc.readyReadStandardError.connect(read)
        proc.errorOccurred.connect(lambda *_:self.error(f'Cannot run {program}: {proc.errorString()}'))
        def finish(*_):
            read()
            if done: done(''.join(output))
            if proc in self.processes:self.processes.remove(proc)
        proc.finished.connect(finish)
        proc.start(program, args)
        if secret:
            proc.started.connect(lambda: (proc.write((secret+'\n').encode()), proc.closeWriteChannel()))
        return proc

    def pair_adb(self):
        try: address = self.endpoint(self.adb_pair)
        except ValueError: return self.error('Enter a valid IPv4:port from the Android pairing dialog.')
        code,ok=QInputDialog.getText(self,'Pair Android','Six-digit pairing code:',QLineEdit.Password)
        if ok and re.fullmatch(r'\d{6}',code): self.run_process('adb',['pair',address],secret=code)

    def connect_adb(self):
        try: self.run_process('adb',['connect',self.endpoint(self.adb_address)],lambda _:self.adb_devices())
        except ValueError: self.error('Enter a valid IPv4:port from Wireless debugging.')

    def adb_devices(self):
        def fill(output):
            self.serial.clear()
            for line in output.splitlines():
                parts=line.split()
                if len(parts)>1 and parts[1]=='device':self.serial.addItem(parts[0])
        self.run_process('adb',['devices'],fill)

    def cast(self, audio_only):
        if self.cast_process and self.cast_process.state()!=QProcess.NotRunning:return self.error('Stop the current cast first.')
        serial = self.serial.currentText()
        if not serial:return self.error('Connect the phone, then refresh ADB devices.')
        args=['--serial',serial,'--window-title','AirBridge • Android']
        if audio_only:args+=['--no-video','--no-control']
        self.cast_process=self.run_process('scrcpy',args)

    def stop_cast(self):
        if self.cast_process:self.cast_process.terminate()

    def send(self, kind, **data):
        try:
            self.state.send(self.devices.currentData(),kind,**data)
            self.status.setText('Sent to phone • Keep AirBridge open on Android')
        except ValueError as exc:self.error(str(exc))

    def play_file(self, key):
        with self.state.lock:item=self.state.files.get(key)
        if not item:raise ValueError('This file is no longer shared')
        self.player.setSource(QUrl.fromLocalFile(item['path'])); self.player.play(); self.tabs.setCurrentIndex(3)

    def on_event(self, kind, data):
        if kind=='paired':self.refresh(); self.refresh_qr(); self.status.setText('Phone paired successfully')
        elif kind=='files':self.refresh_files()
        elif kind=='clipboard':self.incoming.setPlainText(data); self.status.setText('New text from phone')
        elif kind=='control':
            action=data['action']
            if action=='play-file':
                try:self.play_file(data['file'])
                except ValueError as exc:self.error(str(exc))
            elif not self.player.source().isEmpty():
                if action=='play':self.player.play()
                elif action=='pause':self.player.pause()
                elif action=='play-pause':self.player.pause() if self.player.playbackState()==QMediaPlayer.PlayingState else self.player.play()
                elif action.startswith('volume-'):self.audio.setVolume(max(0,min(1,self.audio.volume()+(0.05 if action=='volume-up' else -0.05))))
                else:self.status.setText('This player has one file. Next/previous require a system playlist.')
            else:
                args=['volume','0.05+' if action=='volume-up' else '0.05-'] if action.startswith('volume-') else [action]
                self.run_process('playerctl',args)

    def refresh(self):
        selected=self.devices.currentData()
        self.devices.clear()
        with self.state.lock:
            for key,item in self.state.devices.items():
                active=time.time()-self.state.last_seen.get(key,0)<8
                self.devices.addItem(('● ' if active else '○ ')+item['name']+(' • online' if active else ' • offline'),key)
            progress=list(self.state.transfers.values())
        idx=self.devices.findData(selected)
        if idx>=0:self.devices.setCurrentIndex(idx)
        self.transfer_status.setText('  |  '.join(progress) or 'No transfer in progress')

    def revoke(self):
        key=self.devices.currentData()
        if key and QMessageBox.question(self,'Revoke device','Disconnect this trusted phone? It will need to pair again.')==QMessageBox.Yes:
            self.state.revoke(key);self.refresh()

    def error(self,text):QMessageBox.warning(self,'AirBridge',text)

    def closeEvent(self,event):
        for process in self.processes:
            process.terminate()
            if not process.waitForFinished(500):process.kill()
        self.server.shutdown();self.server.server_close();event.accept()


def main():
    app=QApplication(sys.argv);app.setStyle('Fusion');app.setStyleSheet(STYLE)
    try:window=Window()
    except OSError as exc:
        QMessageBox.critical(None,'AirBridge',f'Could not start. Is AirBridge already running?\n{exc}');return 1
    window.show();return app.exec()

if __name__=='__main__':sys.exit(main())
