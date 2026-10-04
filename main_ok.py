import sys
import json
import os
import signal
import re
import subprocess
import keyboard
from functools import partial
from PyQt6.QtWidgets import (
    QApplication, QWidget, QPushButton, QVBoxLayout, QGridLayout,
    QHBoxLayout, QFileDialog, QLabel, QLineEdit, QComboBox, QMessageBox,
    QDialog, QDialogButtonBox, QFrame, QInputDialog
)
from PyQt6.QtGui import QIcon, QFont
from PyQt6.QtCore import Qt, QSize

# Attempt to import hidapi
try:
    import hid  # requires: pip install hidapi
    HID_AVAILABLE = True
except ImportError:
    hid = None
    HID_AVAILABLE = False

# Ignore Ctrl+C interrupts
try:
    signal.signal(signal.SIGINT, signal.SIG_IGN)
except:
    pass

CONFIG_PATH = "config.json"
BASE_PATH = getattr(sys, '_MEIPASS', os.path.abspath(os.path.dirname(__file__)))
ICON_DIR = os.path.join(BASE_PATH, "icons")
# TODO: set your actual device VID/PID
VENDOR_ID = 0x1234
PRODUCT_ID = 0xABCD

VALID_KEYS = set([
    'ctrl','alt','shift','win','enter','tab','esc','escape','space','backspace',
    'delete','home','end','insert','pageup','pagedown','left','right','up','down',
    'capslock','numlock','scrolllock','printscreen','pause','menu','apps',
    *[chr(i) for i in range(ord('a'), ord('z')+1)], *[str(i) for i in range(10)]
])

class ShortcutInput(QLineEdit):
    def __init__(self):
        super().__init__()
        self.setPlaceholderText("Press shortcut or type manually")
        self.recording = False
        self.installEventFilter(self)

    def focusInEvent(self, e):
        self.recording = True
        super().focusInEvent(e)

    def focusOutEvent(self, e):
        self.recording = False
        super().focusOutEvent(e)

    def eventFilter(self, source, event):
        if event.type() == event.Type.KeyPress and source is self and self.recording:
            event.accept()
            mods = []
            if event.modifiers() & Qt.KeyboardModifier.ControlModifier: mods.append('ctrl')
            if event.modifiers() & Qt.KeyboardModifier.AltModifier: mods.append('alt')
            if event.modifiers() & Qt.KeyboardModifier.ShiftModifier: mods.append('shift')
            if event.modifiers() & Qt.KeyboardModifier.MetaModifier: mods.append('win')
            key = event.text().lower() or ''
            if not key.isprintable():
                try:
                    key = Qt.Key(event.key()).name.split('_')[-1].lower()
                except:
                    key = ''
            if key and key not in mods:
                mods.append(key)
            self.setText('+'.join(mods))
            return True
        return super().eventFilter(source, event)

class ActionDialog(QDialog):
    def __init__(self, btn_id, action=None, parent=None):
        super().__init__(parent)
        self.setWindowTitle(f"Assign Action to Button {btn_id}")
        self.resize(320, 180)
        self.type_combo = QComboBox()
        self.type_combo.addItems(["text","shortcut","manual shortcut","launch","url"])
        self.type_combo.currentTextChanged.connect(self._on_mode)
        self.value_input = QLineEdit()
        self.shortcut_input = ShortcutInput()
        self.browse_btn = QPushButton("Browse...")
        self.browse_btn.clicked.connect(self._browse)
        self.status = QLabel("")
        self.status.setStyleSheet("color: green; font-weight: bold;")
        btns = QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel
        self.button_box = QDialogButtonBox(btns)
        ok_btn = self.button_box.button(QDialogButtonBox.StandardButton.Ok)
        if ok_btn:
            ok_btn.setAutoDefault(False); ok_btn.setDefault(False)
        self.button_box.accepted.connect(self.accept)
        self.button_box.rejected.connect(self.reject)
        layout = QVBoxLayout(self)
        layout.addWidget(QLabel("Action Type:")); layout.addWidget(self.type_combo)
        layout.addWidget(QLabel("Value:")); layout.addWidget(self.value_input)
        layout.addWidget(self.shortcut_input); layout.addWidget(self.browse_btn)
        layout.addWidget(self.status); layout.addWidget(self.button_box)
        if action:
            t = action.get('type','text'); v = action.get('value','')
            self.type_combo.setCurrentText(t)
            if t == 'shortcut': self.shortcut_input.setText(v)
            else: self.value_input.setText(v)
        self._on_mode(self.type_combo.currentText())
        self.value_input.textChanged.connect(self._validate)
        self.shortcut_input.textChanged.connect(self._validate)
        self._validate()

    def _on_mode(self, mode):
        self.browse_btn.setVisible(mode=='launch')
        self.shortcut_input.setVisible(mode=='shortcut')
        self.value_input.setVisible(mode!='shortcut')
        if mode=='shortcut': self.shortcut_input.setFocus()
        self._validate()

    def _browse(self):
        file, _ = QFileDialog.getOpenFileName(self, "Select File or Executable")
        if file: self.value_input.setText(file)

    def accept(self):
        if self.type_combo.currentText() == 'url':
            v = self.value_input.text()
            if not re.match(r'^https?://', v): v = 'http://' + v; self.value_input.setText(v)
        super().accept()

    def get_action(self):
        t = self.type_combo.currentText()
        if t == 'shortcut': return {'type':'shortcut','value':self.shortcut_input.text()}
        return {'type':t,'value':self.value_input.text()}

    def _validate(self):
        t = self.type_combo.currentText()
        txt = self.shortcut_input.text() if t=='shortcut' else self.value_input.text()
        ok = bool(txt.strip())
        if t == 'manual shortcut': ok = all(p in VALID_KEYS for p in txt.lower().split('+') if p)
        self.status.setText('✅ Valid' if ok else '❌ Invalid')

class MiniKeyMapper(QWidget):
    def __init__(self):
        super().__init__()
        self.setWindowTitle("MiniKeyMapper")
        ico = os.path.join(BASE_PATH, 'mkm.ico')
        if os.path.exists(ico):
            QApplication.setWindowIcon(QIcon(ico)); self.setWindowIcon(QIcon(ico))
        self.resize(1000,800)
        self.actions = [{} for _ in range(18)]
        if os.path.exists(CONFIG_PATH):
            try: arr = json.load(open(CONFIG_PATH)); self.actions = arr[:18] + [{}]*(18-len(arr))
            except: pass
        font = QFont('Segoe UI',9)
        main = QVBoxLayout(self); main.setContentsMargins(10,10,10,10)
        # Side panel
        side = QVBoxLayout()
        for name, fn in [('Clear All', self._clear_all),('Reading Device', self._read_device),('Download', self._download)]:
            btn = QPushButton(name); btn.setFixedHeight(40)
            btn.setStyleSheet("background:#333;color:#fff;border-radius:6px;")
            btn.clicked.connect(fn); side.addWidget(btn)
        # Main grid
        frame = QFrame(); frame.setStyleSheet("background:#222;border:2px solid #666;border-radius:15px;")
        fl = QVBoxLayout(frame); fl.setContentsMargins(20,20,20,20)
        grid = QGridLayout(); grid.setSpacing(15)
        self.buttons=[]
        for i in range(12):
            b=QPushButton(); b.setFont(font)
            b.setStyleSheet("background:#444;color:#fff;border-radius:6px;")
            b.setFixedSize(110,70); b.clicked.connect(partial(self._configure,i))
            self.buttons.append(b); grid.addWidget(b,i//4,i%4)
        fl.addLayout(grid)
        # Encoders
        el = QVBoxLayout(); el.setSpacing(20)
        for r in range(2):
            row = QHBoxLayout(); row.setSpacing(40)
            for c in range(3):
                idx=12+r*3+c; icon=['arrow-ccw.png','click.png','arrow-cw.png'][c]
                b=QPushButton(); b.setIcon(QIcon(os.path.join(ICON_DIR,icon)))
                sz=QSize(32,32) if c!=1 else QSize(48,48); rad=40 if c!=1 else 50
                b.setIconSize(sz); b.setFixedSize(rad*2,rad*2)
                b.setStyleSheet(f"background:#666;border-radius:{rad}px;")
                b.clicked.connect(partial(self._configure,idx))
                self.buttons.append(b); row.addWidget(b)
            el.addLayout(row)
        fl.addLayout(el)
        # Combine layouts
        top = QHBoxLayout(); top.addWidget(frame,4); top.addLayout(side,1)
        main.addLayout(top)
        # Footer buttons
        for label,color,fn in [('💾 Save','#2e7d32',self._save),('🧪 Test','#1565c0',self._test)]:
            b=QPushButton(label); b.setFont(font); b.setFixedHeight(44)
            b.setStyleSheet(f"background:{color};color:#fff;border-radius:6px;")
            b.clicked.connect(fn); main.addWidget(b)
        for i in range(18): self._update(i)

    def _configure(self,i):
        dlg=ActionDialog(i+1,action=self.actions[i],parent=self)
        if dlg.exec(): self.actions[i]=dlg.get_action(); self._update(i)

    def _update(self,i):
        if i<len(self.buttons):
            b,a=self.buttons[i],self.actions[i]
            if a: b.setIcon(QIcon(os.path.join(ICON_DIR,f"{a['type']}.png")))
            b.setText(f"{i+1}\n{a.get('type','NULL')}\n{a.get('value','')}")

    def _clear_all(self):
        self.actions=[{} for _ in range(18)]
        for i in range(18): self._update(i)

    def _read_device(self):
        if not HID_AVAILABLE:
            msg = "Le module hidapi n'est pas installé.\nVeuillez exécuter : pip install hidapi"
            QMessageBox.warning(self,'HID unavailable',msg)
            return
        try:
            dev=hid.device(); dev.open(VENDOR_ID,PRODUCT_ID)
        except:
            devs=hid.enumerate()
            if not devs: QMessageBox.critical(self,'Read Error','Aucun HID trouvé'); return
            items=[f"{hex(d['vendor_id'])}:{hex(d['product_id'])} – {d.get('product_string','')}" for d in devs]
            choice,ok=QInputDialog.getItem(self,'Select HID','Périphérique:',items,0,False)
            if not ok: return
            d=devs[items.index(choice)]
            try: dev=hid.device(); dev.open(d['vendor_id'],d['product_id'])
            except Exception as e: QMessageBox.critical(self,'Read Error',f"Impossible d'ouvrir: {e}"); return
        try:
            data=dev.get_feature_report(1,64); dev.close()
            for idx in range(18):
                code=data[1+idx] if len(data)>1+idx else 0
                self.actions[idx]={'type':'raw','value':hex(code)}; self._update(idx)
            QMessageBox.information(self,'Read','Lecture brute terminée')
        except Exception as e:
            QMessageBox.critical(self,'Read Error',str(e))

    def _download(self):
        if not HID_AVAILABLE: QMessageBox.warning(self,'HID unavailable','hidapi non dispo'); return
        try:
            buf=bytearray(64)
            dev=hid.device(); dev.open(VENDOR_ID,PRODUCT_ID)
            dev.send_feature_report(buf); dev.close()
            QMessageBox.information(self,'Download','Ecriture terminée')
        except Exception as e:
            QMessageBox.critical(self,'Write Error',str(e))

    def _save(self):
        json.dump(self.actions,open(CONFIG_PATH,'w'),indent=2)
        QMessageBox.information(self,'Saved','Configuration saved')

    def _test(self):
        for a in self.actions:
            if not a: continue
            t,v=a['type'],a['value']
            if t=='text': keyboard.write(v)
            elif t in ['shortcut','manual shortcut']: keyboard.send(v)
            elif t=='launch': subprocess.Popen(v,shell=True)
            elif t=='url': subprocess.Popen(['start',v],shell=True)

if __name__=='__main__':
    app=QApplication(sys.argv)
    w=MiniKeyMapper(); w.show(); sys.exit(app.exec())
