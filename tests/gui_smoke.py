"""Run separately: QT_QPA_PLATFORM=offscreen python3 tests/gui_smoke.py"""
import os
from pathlib import Path
import sys
import tempfile
os.environ.setdefault('QT_QPA_PLATFORM','offscreen')
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'desktop'))
from PySide6.QtWidgets import QApplication
from app import Window,STYLE

with tempfile.TemporaryDirectory() as directory:
    os.environ['XDG_DATA_HOME']=directory
    app=QApplication([])
    app.setStyle('Fusion');app.setStyleSheet(STYLE)
    window=Window();window.show()
    for index in range(5):
        window.tabs.setCurrentIndex(index);app.processEvents()
    sample=Path(directory)/'sample.txt';sample.write_text('AirBridge')
    window.state.publish(sample);app.processEvents()
    assert window.file_list.count()==1
    paired=window.state.pair(window.state.pair_code,'Test phone');app.processEvents()
    assert window.devices.count()==1
    window.on_event('clipboard','Phone to PC')
    assert window.incoming.toPlainText()=='Phone to PC'
    window.send('clipboard',text='PC to phone')
    assert window.state.events[paired['device']][-1]['text']=='PC to phone'
    window.file_list.setCurrentRow(0);window.unshare()
    assert window.file_list.count()==0 and sample.exists()
    window.close()
    print('GUI smoke checks passed')
