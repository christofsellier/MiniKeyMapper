# MiniKeyMapper — Copyright (C) 2025-2026 les contributeurs de MiniKeyMapper
# SPDX-License-Identifier: GPL-3.0-or-later
"""Interface MiniKeyMapper : édition du profil, envoi au clavier, icône de barre des tâches."""
import copy
import json
import os
import sys
import threading
from functools import partial

from PyQt6.QtCore import Qt, QTimer, pyqtSignal, QObject, QMimeData, QProcess, QTranslator, QLibraryInfo
from PyQt6.QtGui import QIcon, QFont, QAction, QPixmap, QColor, QDrag, QShortcut, QKeySequence
from PyQt6.QtNetwork import QLocalServer, QLocalSocket
from PyQt6.QtWidgets import (
    QApplication, QWidget, QPushButton, QVBoxLayout, QGridLayout, QHBoxLayout,
    QFileDialog, QLabel, QLineEdit, QComboBox, QMessageBox, QDialog,
    QDialogButtonBox, QFrame, QRadioButton, QButtonGroup, QSpinBox, QStackedWidget,
    QSystemTrayIcon, QMenu, QTabBar, QFormLayout, QListWidget, QListWidgetItem, QTextBrowser,
    QColorDialog,
)

from . import apps, config, device
from .listener import TriggerListener, run_action
from .recorder import HotkeyRecorder
from .about import APP_VERSION, AboutDialog
from .i18n import tr
from . import i18n

BASE_PATH = getattr(sys, '_MEIPASS', config.APP_DIR)
ICON_PATH = os.path.join(BASE_PATH, 'mkm.ico')
RUN_KEY = r'Software\Microsoft\Windows\CurrentVersion\Run'
APP_NAME = 'MiniKeyMapper'
HELP_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'help')

SHORT_KINDS = {
    ('device', 'keys'): 'Raccourci', ('device', 'text'): 'Texte', ('device', 'media'): 'Média',
    ('device', 'mouse'): 'Souris', ('pc', 'text'): 'Texte', ('pc', 'shortcut'): 'Raccourci',
    ('pc', 'launch'): 'Lancer', ('pc', 'url'): 'URL',
}  # traduits à l'affichage

MEDIA_LABELS = {
    'volumeup': "Volume +", 'volumedown': "Volume −", 'mute': "Muet", 'play': "Lecture / pause",
    'next': "Piste suivante", 'previous': "Piste précédente", 'stop': "Stop",
    'brightnessup': "Luminosité +", 'brightnessdown': "Luminosité −", 'calculator': "Calculatrice",
    'screenlock': "Verrouiller l'écran", 'favorites': "Favoris", 'webhome': "Page d'accueil web",
    'webback': "Page précédente (web)", 'webforward': "Page suivante (web)",
}
MOUSE_LABELS = {
    'left': "Clic gauche", 'right': "Clic droit", 'middle': "Clic milieu",
    'wheelup': "Molette vers le haut", 'wheeldown': "Molette vers le bas",
    'zoomin': "Zoom avant (Ctrl + molette)", 'zoomout': "Zoom arrière (Ctrl + molette)",
}

LED_MODE_LABELS = {
    None: "Inchangé", 'off': "Éteintes", 'backlight': "Rétroéclairage fixe",
    'press': "Allumage de la touche pressée", 'shock': "Effet choc à l'appui",
    'shock2': "Effet choc 2 à l'appui",
}
LED_COLOR_LABELS = {
    'white': ("Blanc", '#ffffff'), 'red': ("Rouge", '#e53935'), 'orange': ("Orange", '#fb8c00'),
    'yellow': ("Jaune", '#fdd835'), 'green': ("Vert", '#43a047'), 'cyan': ("Cyan", '#00bcd4'),
    'blue': ("Bleu", '#1e88e5'), 'purple': ("Violet", '#8e24aa'),
}

STYLE = """
QWidget { font-family: 'Segoe UI'; font-size: 9pt; }
#pad { background: #222; border: 2px solid #555; border-radius: 15px; }
QPushButton[class="key"] { background: #444; color: #fff; border-radius: 6px; padding: 4px; text-align: center; }
QPushButton[class="key"]:hover { background: #555; }
QPushButton[class="key"][mode="device"] { background: #2e5d3a; }
QPushButton[class="key"][mode="pc"] { background: #1f4f80; }
QPushButton[class="knob"] {
    color: #fff; border-radius: 46px; border: 4px solid #15191e; font-size: 8pt;
    background: qradialgradient(cx:0.35, cy:0.3, radius:0.85, fx:0.35, fy:0.3,
                                stop:0 #5d6570, stop:0.75 #23282f);
}
QPushButton[class="knob"]:hover { border-color: #555; }
QPushButton[class="knob"][mode="device"] { border-color: #3f9562; }
QPushButton[class="knob"][mode="pc"] { border-color: #4a8fd1; }
QPushButton[class="side"] { background: #333; color: #fff; border-radius: 6px; padding: 8px; }
QPushButton[class="side"]:hover { background: #444; }
"""


class ShortcutInput(QWidget):
    """Champ de raccourci : saisie manuelle, ou bouton « Enregistrer » qui capture la
    combinaison avant Windows et les autres applis (voir recorder.py)."""

    def __init__(self):
        super().__init__()
        lay = QHBoxLayout(self); lay.setContentsMargins(0, 0, 0, 0)
        self.edit = QLineEdit()
        self.edit.setPlaceholderText(tr("ex. ctrl+shift+s · win+r, n, o, t, e, p, a, d, enter"))
        self.button = QPushButton(tr("⏺ Enregistrer"))
        self.button.setToolTip(tr("Cliquez puis appuyez sur la combinaison et relâchez.\n"
                                  "Elle est capturée même si une autre application l'utilise déjà."))
        self.button.clicked.connect(self._toggle)
        self.button.setMinimumWidth(self.button.sizeHint().width() + 8)  # texte jamais rogné
        lay.addWidget(self.edit, 1); lay.addWidget(self.button)
        self.textChanged = self.edit.textChanged
        self.recorder = HotkeyRecorder(self)
        self.recorder.finished.connect(self._recorded)

    def text(self):
        return self.edit.text()

    def setText(self, text):
        self.edit.setText(text)

    def _toggle(self):
        if self.recorder.active:
            self.recorder.cancel()
            return
        self._previous = self.edit.text()
        self.edit.clear()
        self.edit.setPlaceholderText(tr("Appuyez sur la combinaison, puis relâchez…"))
        self.button.setText(tr("Annuler"))
        self.edit.setStyleSheet("background: #fff3cd;")
        self.recorder.start()

    def _recorded(self, combo):
        self.edit.setPlaceholderText(tr("ex. ctrl+shift+s · win+r, n, o, t, e, p, a, d, enter"))
        self.button.setText(tr("⏺ Enregistrer"))
        self.edit.setStyleSheet("")
        self.edit.setText(combo or self._previous)

    def hideEvent(self, event):
        if self.recorder.active:  # ne jamais laisser le hook actif
            self.recorder.cancel()
        super().hideEvent(event)


class ActionDialog(QDialog):
    def __init__(self, title, action, parent=None):
        super().__init__(parent)
        self.setWindowTitle(title)
        self.setMinimumWidth(500)
        # Modal pour la fenêtre principale seulement : l'aide (F1) reste utilisable à côté
        self.setWindowModality(Qt.WindowModality.WindowModal)
        action = action or {}

        self.mode_device = QRadioButton(tr("Dans le clavier (fonctionne sans l'application)"))
        self.mode_pc = QRadioButton(tr("Par l'application PC (texte, programme, URL…)"))
        self.mode_none = QRadioButton(tr("Non configuré"))
        group = QButtonGroup(self)
        for b in (self.mode_device, self.mode_pc, self.mode_none):
            group.addButton(b)
            b.toggled.connect(self._refresh)

        self.kind = QComboBox()
        self.kind.currentIndexChanged.connect(self._refresh)

        # Éditeurs de valeur
        self.stack = QStackedWidget()
        self.line = QLineEdit()
        self.shortcut = ShortcutInput()
        self.media = QComboBox()
        for k in device.MEDIA_CODES:
            if k != 'prev':
                self.media.addItem(tr(MEDIA_LABELS.get(k, k)), k)
        self.mouse = QComboBox()
        for k, label in MOUSE_LABELS.items():
            self.mouse.addItem(tr(label), k)
        launch = QWidget(); hl = QHBoxLayout(launch); hl.setContentsMargins(0, 0, 0, 0)
        self.launch = QLineEdit(); browse = QPushButton(tr("Parcourir…"))
        browse.clicked.connect(self._browse)
        pick = QPushButton(tr("Applications…"))
        pick.setToolTip(tr("Choisir parmi les applications du menu Démarrer (recommandé pour les applications du Store, ex. Teams)"))
        pick.clicked.connect(self._pick_app)
        hl.addWidget(self.launch); hl.addWidget(pick); hl.addWidget(browse)
        for w in (self.line, self.shortcut, self.media, self.mouse, launch):
            self.stack.addWidget(w)
        for w in (self.line, self.shortcut, self.launch):
            w.textChanged.connect(self._validate)

        self.delay = QSpinBox(); self.delay.setRange(0, 6000); self.delay.setSuffix(" ms")
        self.delay_label = QLabel(tr("Délai entre frappes :"))
        self.method = QComboBox()
        self.method.addItem(tr("Coller via le presse-papiers (fiable)"), 'paste')
        self.method.addItem(tr("Frapper caractère par caractère"), 'type')
        self.method_label = QLabel(tr("Méthode :"))
        self.help = QLabel(); self.help.setWordWrap(True); self.help.setStyleSheet("color: #666;")
        # Hauteur réservée : un QLabel multi-ligne ne fait pas grandir la fenêtre tout seul,
        # Qt écrasait alors les champs de saisie.
        self.help.setMinimumHeight(self.help.fontMetrics().lineSpacing() * 4 + 4)
        self.help.setAlignment(Qt.AlignmentFlag.AlignTop)
        self.status = QLabel()

        test = QPushButton(tr("Tester l'action"))
        test.clicked.connect(self._test)
        self.buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel)
        self.buttons.accepted.connect(self.accept)
        self.buttons.rejected.connect(self.reject)
        self.buttons.addButton(test, QDialogButtonBox.ButtonRole.ActionRole)
        help_btn = QPushButton(tr("Aide"))
        help_btn.clicked.connect(self._help)
        self.buttons.addButton(help_btn, QDialogButtonBox.ButtonRole.HelpRole)
        QShortcut(QKeySequence('F1'), self, activated=self._help)

        lay = QVBoxLayout(self)
        lay.setSizeConstraint(QVBoxLayout.SizeConstraint.SetMinimumSize)
        for b in (self.mode_device, self.mode_pc, self.mode_none):
            lay.addWidget(b)
        form = QFormLayout()
        form.addRow(tr("Type :"), self.kind)
        form.addRow(tr("Valeur :"), self.stack)
        self.label_edit = QLineEdit()
        self.label_edit.setMaxLength(30)
        self.label_edit.setPlaceholderText(tr("Facultatif : texte affiché sur la touche (ex. Google)"))
        self.label_label = QLabel(tr("Nom affiché :"))
        form.addRow(self.label_label, self.label_edit)
        form.addRow(self.delay_label, self.delay)
        form.addRow(self.method_label, self.method)
        lay.addLayout(form)
        lay.addWidget(self.help)
        lay.addWidget(self.status)
        lay.addWidget(self.buttons)

        # État initial
        mode = action.get('mode')
        {'device': self.mode_device, 'pc': self.mode_pc}.get(mode, self.mode_none).setChecked(True)
        self._fill_kinds()
        if mode:
            idx = self.kind.findData(action.get('kind'))
            self.kind.setCurrentIndex(max(idx, 0))
            value = action.get('value', '')
            if (action.get('kind') == 'launch' and not value.startswith(apps.APPS_PREFIX)
                    and not os.path.exists(value)):
                value = apps.store_app_id(value) or value
            self._set_value(value)
            self.label_edit.setText(action.get('label', ''))
            self.delay.setValue(int(action.get('delay', 0) or 0))
            self.method.setCurrentIndex(max(self.method.findData(action.get('method', 'paste')), 0))
        self._refresh()

    # --- helpers -----------------------------------------------------------
    def _mode(self):
        if self.mode_device.isChecked(): return 'device'
        if self.mode_pc.isChecked(): return 'pc'
        return None

    def _fill_kinds(self):
        self.kind.blockSignals(True)
        current = self.kind.currentData()
        self.kind.clear()
        kinds = config.DEVICE_KINDS if self._mode() == 'device' else config.PC_KINDS
        for k, label in kinds.items():
            self.kind.addItem(tr(label), k)
        self.kind.setCurrentIndex(0)
        self.kind.blockSignals(False)
        self._last_mode = self._mode()

    def _editor(self):
        mode, kind = self._mode(), self.kind.currentData()
        if kind in ('keys', 'shortcut'): return self.shortcut
        if kind == 'media': return self.media
        if kind == 'mouse': return self.mouse
        if kind == 'launch': return self.stack.widget(4)
        return self.line

    def _value(self):
        ed = self._editor()
        if ed is self.media: return self.media.currentData()
        if ed is self.mouse: return self.mouse.currentData()
        if ed is self.stack.widget(4): return self.launch.text().strip()
        return ed.text() if ed is self.line else ed.text().strip()

    def _set_value(self, v):
        for w in (self.line, self.shortcut, self.launch):
            w.setText(v)
        for combo in (self.media, self.mouse):
            i = combo.findData(v)
            if i >= 0: combo.setCurrentIndex(i)

    def _refresh(self, *_):
        mode = self._mode()
        if getattr(self, '_last_mode', None) != mode and mode:
            self._fill_kinds()
        enabled = mode is not None
        self.kind.setEnabled(enabled); self.stack.setEnabled(enabled)
        kind = self.kind.currentData()
        self.stack.setCurrentWidget(self._editor())
        seq = mode == 'device' and kind in ('keys', 'text')
        self.delay.setVisible(seq); self.delay_label.setVisible(seq)
        pc_text = mode == 'pc' and kind == 'text'
        self.method.setVisible(pc_text); self.method_label.setVisible(pc_text)
        self.help.setText(tr({
            ('device', 'keys'): "Combinaison ou séquence séparée par des virgules, jusqu'à 18 : "
                                "ctrl+c · win+r, n, o, t, e, p, a, d, enter. Noms : enter, esc, tab, space, "
                                "f1–f24, up, down, left, right, home, end, delete, plus, comma.",
            ('device', 'text'): "Tapé par le clavier lui-même. 18 caractères max, sans touches mortes "
                                "(ê, ë…). Pour du texte plus long, utilisez le mode PC.",
            ('device', 'media'): "Touche multimédia standard.",
            ('device', 'mouse'): "Clic ou cran de molette souris.",
            ('pc', 'text'): "Texte libre, toute longueur, accents compris. Nécessite que l'application soit lancée. "
                            "« Coller » restaure ensuite le texte du presse-papiers ; « Frapper » sert "
                            "pour les applications qui refusent Ctrl+V.",
            ('pc', 'shortcut'): "Raccourci exécuté par le PC (syntaxe keyboard : ctrl+alt+t, win+h…).",
            ('pc', 'launch'): "Programme, fichier ou commande à lancer.",
            ('pc', 'url'): "Adresse web (http:// ajouté si absent).",
        }.get((mode, kind), "")) if mode else "")
        self._validate()
        QTimer.singleShot(0, self.adjustSize)

    def _browse(self):
        f, _ = QFileDialog.getOpenFileName(self, tr("Choisir un programme ou un fichier"))
        if f:
            f = os.path.normpath(f)
            # Un exe du Store change de chemin à chaque mise à jour : on prend son identifiant stable
            self.launch.setText(apps.store_app_id(f) or f)

    def _pick_app(self):
        dlg = AppPicker(self)
        if dlg.exec() and dlg.selected:
            self.launch.setText(dlg.selected)

    def get_action(self):
        mode = self._mode()
        if not mode:
            return {}
        a = {'mode': mode, 'kind': self.kind.currentData(), 'value': self._value()}
        if a['kind'] == 'url' and a['value'] and '://' not in a['value']:
            a['value'] = 'http://' + a['value']
        if mode == 'device' and a['kind'] in ('keys', 'text') and self.delay.value():
            a['delay'] = self.delay.value()
        if mode == 'pc' and a['kind'] == 'text' and self.method.currentData() == 'type':
            a['method'] = 'type'
        if self.label_edit.text().strip():
            a['label'] = self.label_edit.text().strip()
        return a

    def _validate(self, *_):
        try:
            config.validate(self.get_action())
            self.status.setText(tr("✅ Valide")); self.status.setStyleSheet("color: #2e7d32; font-weight: bold;")
            ok = True
        except Exception as e:
            self.status.setText(f"❌ {e}"); self.status.setStyleSheet("color: #c62828; font-weight: bold;")
            ok = False
        self.buttons.button(QDialogButtonBox.StandardButton.Ok).setEnabled(ok)
        return ok

    def _test(self):
        a = self.get_action()
        if not a or not self._validate():
            return
        if a['mode'] == 'pc':
            QTimer.singleShot(1500, lambda: run_action(a))
            self.status.setText(tr("⏳ Exécution dans 1,5 s : placez le curseur à l'endroit voulu…"))
        else:
            QMessageBox.information(self, tr("Test"), tr("Les actions « clavier » se testent après "
                                    "« Envoyer au clavier », en appuyant sur la touche."))

    def _help(self):
        kind = self.kind.currentData() if self._mode() else None
        section = {'keys': 'shortcut', 'shortcut': 'shortcut', 'text': 'text',
                   'launch': 'launch', 'url': 'launch'}.get(kind, 'edit')
        HelpWindow.open(section)

    def accept(self):
        if self._validate():
            super().accept()


class AppPicker(QDialog):
    """Liste filtrable des applis du menu Démarrer."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowTitle(tr("Choisir une application"))
        self.resize(420, 480)
        self.selected = None
        self.search = QLineEdit(); self.search.setPlaceholderText(tr("Rechercher…"))
        self.list = QListWidget()
        lay = QVBoxLayout(self); lay.addWidget(self.search); lay.addWidget(self.list)
        bb = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel)
        bb.accepted.connect(self._accept); bb.rejected.connect(self.reject); lay.addWidget(bb)
        self.search.textChanged.connect(self._filter)
        self.list.itemDoubleClicked.connect(lambda *_: self._accept())
        QApplication.setOverrideCursor(Qt.CursorShape.WaitCursor)
        try:
            entries = apps.list_start_apps()
        except Exception as e:
            entries = []
            QMessageBox.warning(self, tr("Applications"), tr("Liste des applications indisponible : {e}", e=e))
        finally:
            QApplication.restoreOverrideCursor()
        for name, app_id in entries:
            item = QListWidgetItem(name)
            item.setData(Qt.ItemDataRole.UserRole, app_id)
            item.setToolTip(app_id)
            self.list.addItem(item)
        self.search.setFocus()

    def _filter(self, text):
        text = text.lower()
        for i in range(self.list.count()):
            item = self.list.item(i)
            item.setHidden(text not in item.text().lower())

    def _accept(self):
        item = self.list.currentItem()
        if item and not item.isHidden():
            app_id = item.data(Qt.ItemDataRole.UserRole)
            # Applis classiques : AppID = chemin de l'exe, on garde le chemin direct si possible
            self.selected = app_id if os.path.exists(app_id) else apps.APPS_PREFIX + app_id
            self.accept()


class HelpWindow(QDialog):
    """Mode d'emploi (HTML), non modal, avec sommaire cliquable."""

    _instance = None

    def __init__(self):
        super().__init__(None)
        self.setWindowTitle(tr("MiniKeyMapper — mode d'emploi"))
        if os.path.exists(ICON_PATH):
            self.setWindowIcon(QIcon(ICON_PATH))
        self.resize(760, 680)
        self.browser = QTextBrowser()
        self.browser.setOpenExternalLinks(True)
        lay = QVBoxLayout(self); lay.setContentsMargins(0, 0, 0, 0); lay.addWidget(self.browser)
        name = 'aide_fr.html' if i18n.language() == 'fr' else 'help_en.html'
        try:
            with open(os.path.join(HELP_DIR, name), encoding='utf-8') as f:
                html = f.read().replace('{version}', APP_VERSION)
        except OSError as e:
            html = f"<p>{tr('Aide introuvable : {e}', e=e)}</p>"
        self.browser.setHtml(html)

    @classmethod
    def open(cls, section=None):
        if cls._instance is None:
            cls._instance = cls()
        win = cls._instance
        win.show(); win.raise_(); win.activateWindow()
        if section:
            win.browser.scrollToAnchor(section)
        else:
            win.browser.verticalScrollBar().setValue(0)


class Signals(QObject):
    error = pyqtSignal(str)


SLOT_MIME = 'application/x-minikeymapper-slot'


class SlotButton(QPushButton):
    """Touche de l'interface : clic = éditer, glisser = échanger, Ctrl+glisser = copier."""

    dropped = pyqtSignal(int, int, int, bool)  # couche source, slot source, slot cible, copie

    def __init__(self, slot, window):
        super().__init__()
        self.slot, self.window_ = slot, window
        self.setAcceptDrops(True)
        self._press_pos = None
        self.base_style = ""

    def set_base_style(self, css):
        self.base_style = css
        self.setStyleSheet(css)

    def contextMenuEvent(self, e):
        self.window_._key_context_menu(self.slot, e.globalPos())

    def mousePressEvent(self, e):
        if e.button() == Qt.MouseButton.LeftButton:
            self._press_pos = e.position().toPoint()
        super().mousePressEvent(e)

    def mouseMoveEvent(self, e):
        if (self._press_pos is None or not e.buttons() & Qt.MouseButton.LeftButton
                or (e.position().toPoint() - self._press_pos).manhattanLength()
                < QApplication.startDragDistance()):
            return super().mouseMoveEvent(e)
        if not self.window_.profile['layers'][self.window_.layer][self.slot]:
            return  # rien à déplacer depuis une touche vide
        self._press_pos = None
        self.setDown(False)
        mime = QMimeData()
        mime.setData(SLOT_MIME, f'{self.window_.layer}:{self.slot}'.encode())
        drag = QDrag(self)
        drag.setMimeData(mime)
        drag.setPixmap(self.grab())
        drag.setHotSpot(e.position().toPoint())
        drag.exec(Qt.DropAction.MoveAction | Qt.DropAction.CopyAction, Qt.DropAction.MoveAction)

    def dragEnterEvent(self, e):
        if e.mimeData().hasFormat(SLOT_MIME):
            e.acceptProposedAction()
            self.setStyleSheet("border: 2px dashed #ffd54f;")

    def dragLeaveEvent(self, e):
        self.setStyleSheet(self.base_style)

    def dropEvent(self, e):
        self.setStyleSheet(self.base_style)
        layer, slot = map(int, bytes(e.mimeData().data(SLOT_MIME)).decode().split(':'))
        copy_ = bool(e.modifiers() & Qt.KeyboardModifier.ControlModifier)
        e.setDropAction(Qt.DropAction.CopyAction if copy_ else Qt.DropAction.MoveAction)
        e.accept()
        self.dropped.emit(layer, slot, self.slot, copy_)


class LayerTabs(QTabBar):
    """Onglets de couche : survoler un onglet pendant un glisser affiche cette couche."""

    def __init__(self):
        super().__init__()
        self.setAcceptDrops(True)

    def dragEnterEvent(self, e):
        if e.mimeData().hasFormat(SLOT_MIME):
            e.accept()

    def dragMoveEvent(self, e):
        i = self.tabAt(e.position().toPoint())
        if i >= 0 and i != self.currentIndex():
            self.setCurrentIndex(i)
        e.ignore()  # on ne dépose pas sur l'onglet lui-même


class MainWindow(QWidget):
    def __init__(self, listener):
        super().__init__()
        self.listener = listener
        self.profile = config.load()
        self.saved = copy.deepcopy(self.profile)
        self.flashed = self.profile.get('flashed')  # couches telles qu'écrites dans le clavier
        self.flashed_leds = self.profile.get('flashed_leds', [None] * config.NUM_LAYERS)
        self.flashed_leds_rgb = self.profile.get('flashed_leds_rgb', [None] * config.NUM_LAYERS)
        self._was_connected = False
        self.layer = 0
        self.really_quit = False
        self.tray = None
        self._hinted = False

        self.setWindowTitle(f"{APP_NAME} {APP_VERSION}")
        if os.path.exists(ICON_PATH):
            self.setWindowIcon(QIcon(ICON_PATH))
        self.setStyleSheet(STYLE)
        self.resize(900, 620)

        root = QVBoxLayout(self)
        self.tabs = LayerTabs()
        for i in range(config.NUM_LAYERS):
            self.tabs.addTab(tr("Couche {n}", n=i + 1))
        self.tabs.currentChanged.connect(self._set_layer)
        root.addWidget(self.tabs)

        # LED de la couche (réglage global : le clavier ne gère pas de couleur par touche)
        led_outer = QHBoxLayout(); root.addLayout(led_outer)
        self.led_classic = QWidget(); led_outer.addWidget(self.led_classic)
        led_row = QHBoxLayout(self.led_classic); led_row.setContentsMargins(0, 0, 0, 0)
        led_row.addWidget(QLabel(tr("💡 LED de cette couche :")))
        self.led_mode = QComboBox()
        for key, label in LED_MODE_LABELS.items():
            self.led_mode.addItem(tr(label), key)
        self.led_color = QComboBox()
        self.led_test = QPushButton(tr("Essayer"))
        self.led_test.setToolTip(tr("Applique tout de suite ce réglage LED au clavier, pour voir le rendu"))
        self.led_test.clicked.connect(self._try_led)
        led_row.addWidget(self.led_mode); led_row.addWidget(self.led_color); led_row.addWidget(self.led_test)
        led_row.addStretch()
        self.led_mode.currentIndexChanged.connect(self._led_changed)
        self.led_color.currentIndexChanged.connect(self._led_changed)

        # LED des claviers RGB : mode + couleur de couche, couleur propre par touche (clic droit)
        self.led_rgb = QWidget(); led_outer.addWidget(self.led_rgb)
        rgb_row = QHBoxLayout(self.led_rgb); rgb_row.setContentsMargins(0, 0, 0, 0)
        rgb_row.addWidget(QLabel(tr("💡 LED de cette couche :")))
        self.rgb_mode = QComboBox()
        self.rgb_mode.addItem(tr("Inchangé"), None)
        for m, (label, _) in device.RGB_LED_MODES.items():
            self.rgb_mode.addItem(tr(label), m)
        self.rgb_color = QPushButton(); self.rgb_color.setFixedWidth(110)
        self.rgb_color.setToolTip(tr("Couleur de toute la couche (une touche peut avoir la sienne : clic droit sur la touche)"))
        self.rgb_color.clicked.connect(self._pick_layer_color)
        self.rgb_test = QPushButton(tr("Essayer"))
        self.rgb_test.setToolTip(tr("Applique tout de suite ce réglage LED au clavier, pour voir le rendu"))
        self.rgb_test.clicked.connect(self._try_led)
        hint = QLabel(tr("Clic droit sur une touche : couleur propre")); hint.setStyleSheet("color:#888;")
        for w in (self.rgb_mode, self.rgb_color, self.rgb_test, hint):
            rgb_row.addWidget(w)
        rgb_row.addStretch()
        self.rgb_mode.currentIndexChanged.connect(self._rgb_mode_changed)
        led_outer.addStretch()

        top = QHBoxLayout(); root.addLayout(top)
        pad = QFrame(); pad.setObjectName('pad'); top.addWidget(pad, 4)
        pl = QHBoxLayout(pad); pl.setContentsMargins(20, 20, 20, 20); pl.setSpacing(30)

        grid = QGridLayout(); grid.setSpacing(12); pl.addLayout(grid)
        self.slot_buttons = []
        for i in range(device.NUM_BUTTONS):
            b = self._make_key(i, 120, 80)
            grid.addWidget(b, i // 4, i % 4)

        knobs = QVBoxLayout(); knobs.setSpacing(18); pl.addLayout(knobs)
        for k in range(device.NUM_KNOBS):
            box = QVBoxLayout(); box.setSpacing(4)
            title = QLabel(tr("Molette {n}", n=k + 1)); title.setStyleSheet("color:#bbb;")
            title.setAlignment(Qt.AlignmentFlag.AlignCenter); box.addWidget(title)
            row = QHBoxLayout(); row.setSpacing(6)
            for a in range(3):
                if a == 1:  # appui : dessiné comme une molette ronde, entre ses deux rotations
                    b = self._make_key(device.NUM_BUTTONS + 3 * k + a, 92, 92, 'knob')
                    row.addWidget(b, 0, Qt.AlignmentFlag.AlignVCenter)
                    continue
                b = self._make_key(device.NUM_BUTTONS + 3 * k + a, 84, 70)
                row.addWidget(b)
            box.addLayout(row); knobs.addLayout(box)
        knobs.addStretch()

        side = QVBoxLayout(); top.addLayout(side, 1)
        for label, fn in [("⬇ Envoyer au clavier", self._flash), ("💾 Enregistrer", self._save),
                          ("Copier la couche…", self._copy_layer), ("Vider la couche", self._clear_layer),
                          ("Restaurer usine (couche 1)", self._factory),
                          ("❓ Aide", lambda: HelpWindow.open()), ("ℹ️ À propos", self._about)]:
            b = QPushButton(tr(label)); b.setProperty('class', 'side'); b.clicked.connect(fn)
            side.addWidget(b)
        side.addStretch()
        lang_row = QHBoxLayout()
        lang_row.addWidget(QLabel("🌐"))
        self.lang_combo = QComboBox()
        self.lang_combo.addItem(tr("Auto (langue de Windows)"), 'auto')
        for code, name in i18n.LANGUAGES.items():
            self.lang_combo.addItem(name, code)
        self.lang_combo.setCurrentIndex(max(self.lang_combo.findData(self.profile.get('language', 'auto')), 0))
        self.lang_combo.currentIndexChanged.connect(self._language_changed)
        lang_row.addWidget(self.lang_combo, 1)
        side.addLayout(lang_row)
        self.device_label = QLabel(); self.device_label.setWordWrap(True)
        side.addWidget(self.device_label)

        legend = QLabel("<span style='color:#2e5d3a'>■</span> " + tr("dans le clavier") + " &nbsp; "
                        "<span style='color:#1f4f80'>■</span> " + tr("par l'application PC") + " &nbsp; "
                        "<span style='color:#444'>■</span> " + tr("non configuré (inchangé à l'envoi)"))
        root.addWidget(legend)
        self.state_label = QLabel(); root.addWidget(self.state_label)

        self._show_led_ui()
        self._load_led()
        self.led_test.setEnabled(self._current_led() is not None)
        self._refresh_all()
        self._apply_listener(self.profile)
        QShortcut(QKeySequence('F1'), self, activated=lambda: HelpWindow.open())
        self.timer = QTimer(self); self.timer.timeout.connect(self._poll_device); self.timer.start(2000)
        self._poll_device()

    # --- construction ------------------------------------------------------
    def _make_key(self, slot, w, h, cls='key'):
        b = SlotButton(slot, self); b.setProperty('class', cls); b.setFixedSize(w, h)
        b.clicked.connect(partial(self._edit, slot))
        b.dropped.connect(self._drop)
        b.setToolTip(config.slot_name(slot))
        self.slot_buttons.append(b)
        return b

    def _label(self, slot):
        a = self.profile['layers'][self.layer][slot]
        if slot < device.NUM_BUTTONS:
            head = str(slot + 1)
        else:
            head = ('⟲', '●', '⟳')[(slot - device.NUM_BUTTONS) % 3]
        if not a:
            return f"{head}\n—"
        v = a['value']
        if a.get('label'):
            return f"{head}\n{tr(SHORT_KINDS[a['mode'], a['kind']])}\n{a['label']}"
        if a['kind'] == 'launch':
            v = apps.display_name(v)
        elif a['kind'] == 'url':
            v = url_site(v)
        elif a['kind'] == 'media':
            v = tr(MEDIA_LABELS.get(v, v))
        elif a['kind'] == 'mouse':
            v = tr(MOUSE_LABELS.get(v, v))
        v = v if len(v) <= 16 else v[:15] + '…'
        return f"{head}\n{tr(SHORT_KINDS[a['mode'], a['kind']])}\n{v}"

    def _refresh_all(self):
        for slot, b in enumerate(self.slot_buttons):
            a = self.profile['layers'][self.layer][slot]
            b.setText(self._label(slot))
            b.setToolTip(f"{config.slot_name(slot)}\n{a.get('value', '') if a else tr('non configuré')}")
            b.setProperty('mode', a.get('mode', '') if a else '')
            b.set_base_style(self._key_led_css(slot))
            b.style().unpolish(b); b.style().polish(b)
        dirty = []
        if self.profile != self.saved: dirty.append(tr("modifications non enregistrées"))
        # Le nom affiché ne concerne que l'interface : le changer ne demande pas de renvoi au clavier
        if (without_labels(self.profile['layers']) != without_labels(self.flashed)
                or self.profile['leds'] != self.flashed_leds
                or self.profile['leds_rgb'] != self.flashed_leds_rgb):
            dirty.append(tr("pas encore envoyé au clavier"))
        self.state_label.setText("⚠ " + ", ".join(dirty) if dirty else tr("✔ À jour"))
        self.state_label.setStyleSheet("color:#e65100;" if dirty else "color:#2e7d32;")

    def _poll_device(self):
        found = bool(device.find_devices())
        if found and not self._was_connected:
            kind = device.detect_kind()
            if kind and kind != self.profile.get('keyboard'):
                # Info matérielle, pas une modification de l'utilisateur
                self.profile['keyboard'] = kind
                self.saved['keyboard'] = kind
                try:
                    config.save(self.saved if self.profile != self.saved else self.profile)
                except OSError:
                    pass
                self._show_led_ui()
                self._load_led()
                self._refresh_all()
        self._was_connected = found
        text = tr("🟢 Clavier connecté") if found else tr("🔴 Clavier non détecté")
        if found and self.is_rgb():
            text += " " + tr("(LED RGB)")
        self.device_label.setText(text)

    # --- actions -----------------------------------------------------------
    def _set_layer(self, i):
        self.layer = i
        self._load_led()
        self._refresh_all()

    # --- LED ---------------------------------------------------------------
    def is_rgb(self):
        return self.profile.get('keyboard') == 'rgb'

    def _show_led_ui(self):
        self.led_classic.setVisible(not self.is_rgb())
        self.led_rgb.setVisible(self.is_rgb())

    def _rgb_led(self):
        return self.profile['leds_rgb'][self.layer]

    def _key_led_css(self, slot):
        led = self._rgb_led() if self.is_rgb() else None
        if not led or slot >= device.NUM_BUTTONS or not device.RGB_LED_MODES[led['mode']][1]:
            return ""
        color = (led.get('keys') or {}).get(str(slot), led.get('color', '#ffffff'))
        return f"QPushButton {{ border-bottom: 5px solid {color}; }}"

    def _set_color_button(self, color, enabled):
        pix = QPixmap(14, 14); pix.fill(QColor(color))
        self.rgb_color.setIcon(QIcon(pix))
        self.rgb_color.setText(" " + color.upper())
        self.rgb_color.setEnabled(enabled)

    def _load_rgb_led(self):
        led = self._rgb_led() or {}
        self.rgb_mode.blockSignals(True)
        self.rgb_mode.setCurrentIndex(max(self.rgb_mode.findData(led.get('mode')), 0))
        self.rgb_mode.blockSignals(False)
        mode = led.get('mode')
        self._set_color_button(led.get('color', '#ffffff'),
                               mode is not None and device.RGB_LED_MODES[mode][1])
        self.rgb_test.setEnabled(mode is not None)

    def _rgb_mode_changed(self, *_):
        mode = self.rgb_mode.currentData()
        if mode is None:
            self.profile['leds_rgb'][self.layer] = None
        else:
            led = copy.deepcopy(self._rgb_led() or {'color': '#ffffff'})
            led['mode'] = mode
            self.profile['leds_rgb'][self.layer] = led
        self._load_rgb_led()
        self._refresh_all()

    def _pick_layer_color(self):
        led = self._rgb_led()
        if not led:
            return
        c = QColorDialog.getColor(QColor(led.get('color', '#ffffff')), self, tr("Couleur de la couche"))
        if c.isValid():
            led['color'] = c.name()
            self._load_rgb_led()
            self._refresh_all()

    def _key_context_menu(self, slot, pos):
        if not self.is_rgb() or slot >= device.NUM_BUTTONS:
            return
        menu = QMenu(self)
        pick = menu.addAction(tr("🎨 Couleur LED de cette touche…"))
        reset = menu.addAction(tr("Utiliser la couleur de la couche"))
        led = self._rgb_led()
        reset.setEnabled(bool(led and str(slot) in (led.get('keys') or {})))
        chosen = menu.exec(pos)
        if chosen is None:
            return
        if not led:
            led = {'mode': 1, 'color': '#ffffff'}
            self.profile['leds_rgb'][self.layer] = led
        keys = led.setdefault('keys', {})
        if chosen is pick:
            c = QColorDialog.getColor(QColor(keys.get(str(slot), led.get('color', '#ffffff'))), self,
                                      tr("Couleur LED – touche {n}", n=slot + 1))
            if not c.isValid():
                return
            keys[str(slot)] = c.name()
            if not device.RGB_LED_MODES[led['mode']][1]:
                led['mode'] = 1  # un mode automatique ignorerait la couleur choisie
        elif chosen is reset:
            keys.pop(str(slot), None)
        if not keys:
            led.pop('keys', None)
        self._load_rgb_led()
        self._refresh_all()

    def _load_led(self):
        self._load_rgb_led()
        led = self.profile['leds'][self.layer] or {}
        self._led_loading = True
        self.led_mode.setCurrentIndex(max(self.led_mode.findData(led.get('mode')), 0))
        self._fill_led_colors(led.get('color'))
        self._led_loading = False

    def _fill_led_colors(self, wanted=None):
        mode = self.led_mode.currentData()
        self.led_color.blockSignals(True)
        current = wanted or self.led_color.currentData()
        self.led_color.clear()
        for key, (label, rgb) in LED_COLOR_LABELS.items():
            if key == 'white' and mode != 'backlight':
                continue
            pix = QPixmap(14, 14); pix.fill(QColor(rgb))
            self.led_color.addItem(QIcon(pix), tr(label), key)
        self.led_color.setCurrentIndex(max(self.led_color.findData(current), 0))
        self.led_color.setEnabled(mode not in (None, 'off'))
        self.led_color.blockSignals(False)

    def _current_led(self):
        mode = self.led_mode.currentData()
        if mode is None:
            return None
        return {'mode': mode} if mode == 'off' else {'mode': mode, 'color': self.led_color.currentData()}

    def _led_changed(self, *_):
        if getattr(self, '_led_loading', False):
            return
        if self.sender() is self.led_mode:
            self._fill_led_colors()
        self.profile['leds'][self.layer] = self._current_led()
        self.led_test.setEnabled(self._current_led() is not None)
        self._refresh_all()

    def _try_led(self):
        if self.is_rgb():
            led = self._rgb_led()
            if not led:
                return
            try:
                with device.MiniKeyboard() as kb:
                    kb.set_led_rgb(self.layer, led['mode'], config.rgb_colors(led))
            except Exception as e:
                QMessageBox.critical(self, "LED", str(e))
                return
            if self.layer:
                self.device_label.setText(tr("💡 Envoyé. Passez le clavier sur la couche {n} pour le voir.", n=self.layer + 1))
            return
        led = self._current_led()
        if not led:
            return
        try:
            with device.MiniKeyboard() as kb:
                kb.set_led(self.layer, device.led_code(led['mode'], led.get('color')))
        except Exception as e:
            QMessageBox.critical(self, "LED", str(e))
            return
        if self.layer:
            self.device_label.setText(tr("💡 Envoyé. Passez le clavier sur la couche {n} pour le voir.", n=self.layer + 1))

    def _about(self):
        AboutDialog(BASE_PATH, ICON_PATH, self).exec()

    def _drop(self, src_layer, src_slot, dst_slot, copy_):
        """Glisser-déposer : échange (ou copie avec Ctrl) vers la couche affichée."""
        dst_layer = self.layer
        if (src_layer, src_slot) == (dst_layer, dst_slot):
            return
        layers = self.profile['layers']
        src = layers[src_layer][src_slot]
        if copy_:
            layers[dst_layer][dst_slot] = copy.deepcopy(src)
        else:
            layers[src_layer][src_slot], layers[dst_layer][dst_slot] = layers[dst_layer][dst_slot], src
        self._refresh_all()

    def _edit(self, slot):
        title = tr("Couche {n}", n=self.layer + 1) + f" – {config.slot_name(slot)}"
        dlg = ActionDialog(title, self.profile['layers'][self.layer][slot], self)
        if dlg.exec():
            self.profile['layers'][self.layer][slot] = dlg.get_action()
            self._refresh_all()

    def _save(self, quiet=False):
        try:
            config.save(self.profile)
        except OSError as e:
            QMessageBox.critical(self, tr("Erreur"), tr("Enregistrement impossible : {e}", e=e))
            return False
        self.saved = copy.deepcopy(self.profile)
        self._refresh_all()
        return True

    def _flash(self):
        try:
            triggers = config.assign_triggers(self.profile)
            jobs = []
            for l in range(config.NUM_LAYERS):
                for s in range(config.NUM_SLOTS):
                    hw = config.hardware_action(self.profile, triggers, l, s)
                    if hw:
                        device.bind_frames(s, l, hw)  # valide avant d'écrire quoi que ce soit
                        jobs.append((s, l, hw))
            leds = [(l, device.led_code(led['mode'], led.get('color')))
                    for l, led in enumerate(self.profile['leds']) if led]
            leds_rgb = [(l, led) for l, led in enumerate(self.profile['leds_rgb']) if led]
            if not jobs and not leds and not leds_rgb:
                QMessageBox.information(self, tr("Envoi"), tr("Rien à envoyer : aucune touche ni LED configurée."))
                return
            skipped_leds = False
            n_leds = 0
            skipped = []
            with device.MiniKeyboard() as kb:
                if kb.kind != self.profile.get('keyboard'):
                    self.profile['keyboard'] = kind = kb.kind
                    self.saved['keyboard'] = kind
                    self._show_led_ui()
                # Valide pour CE modèle avant d'écrire quoi que ce soit. Les actions que ce
                # modèle ne gère pas (multimédia/souris sur les claviers RGB) sont ignorées
                # et signalées, au lieu de bloquer tout l'envoi.
                skipped = []
                for job in list(jobs):
                    s, l, hw = job
                    try:
                        kb.frames(s, l, hw)
                    except device.DeviceError:
                        jobs.remove(job)
                        skipped.append(tr("Couche {n}", n=l + 1) + " – " + config.slot_name(s))
                for s, l, hw in jobs:
                    kb.bind(s, l, hw)
                if kb.v2:
                    for l, led in leds_rgb:
                        kb.set_led_rgb(l, led['mode'], config.rgb_colors(led))
                    n_leds = len(leds_rgb)
                else:
                    for l, code in leds:
                        kb.set_led(l, code)
                    n_leds = len(leds)
                    skipped_leds = bool(leds_rgb)
                kb.finish()  # modèles récents : trame de fin après affectations et LED, comme l'original
        except Exception as e:
            QMessageBox.critical(self, tr("Envoi impossible"), str(e))
            return
        self.profile['triggers'] = triggers
        self.profile['flashed'] = copy.deepcopy(self.profile['layers'])
        self.flashed = self.profile['flashed']
        self.profile['flashed_leds'] = copy.deepcopy(self.profile['leds'])
        self.flashed_leds = self.profile['flashed_leds']
        self.profile['flashed_leds_rgb'] = copy.deepcopy(self.profile['leds_rgb'])
        self.flashed_leds_rgb = self.profile['flashed_leds_rgb']
        self._save()
        self._apply_listener(self.profile)
        msg = tr("{n} affectation(s) écrite(s) dans le clavier.", n=len(jobs))
        if skipped:
            msg += "\n\n" + tr("Non envoyé (pas encore pris en charge sur ce clavier, utiliser le mode PC) :") + "\n" + "\n".join(skipped)
        if n_leds:
            msg += "\n" + tr("LED réglées pour {n} couche(s).", n=n_leds)
        if skipped_leds:
            msg += "\n" + tr("Couleurs par touche non envoyées : ce clavier ne les gère pas.")
        QMessageBox.information(self, tr("Envoi"), msg)

    def _apply_listener(self, prof):
        # On se base sur ce qui a réellement été écrit dans le clavier.
        mapping = {}
        flashed = prof.get('flashed')
        if flashed:
            for key, trig in prof.get('triggers', {}).items():
                l, s = map(int, key.split(':'))
                a = flashed[l][s]
                if a.get('mode') == 'pc':
                    mapping[trig] = a
        self.listener.set_mapping(mapping)

    def _copy_layer(self):
        from PyQt6.QtWidgets import QInputDialog
        others = [tr("Couche {n}", n=i + 1) for i in range(config.NUM_LAYERS) if i != self.layer]
        choice, ok = QInputDialog.getItem(self, tr("Copier la couche"),
                                          tr("Copier la couche {n} vers :", n=self.layer + 1), others, 0, False)
        if ok:
            dst = int(choice.split()[-1]) - 1
            self.profile['layers'][dst] = copy.deepcopy(self.profile['layers'][self.layer])
            self.profile['leds'][dst] = copy.deepcopy(self.profile['leds'][self.layer])
            self.profile['leds_rgb'][dst] = copy.deepcopy(self.profile['leds_rgb'][self.layer])
            self._refresh_all()

    def _clear_layer(self):
        self.profile['layers'][self.layer] = [{} for _ in range(config.NUM_SLOTS)]
        self.profile['leds'][self.layer] = None
        self.profile['leds_rgb'][self.layer] = None
        self._load_led()
        self._refresh_all()

    def _factory(self):
        if QMessageBox.question(self, tr("Restaurer"), tr("Remettre la couche 1 dans la configuration "
                                "d'usine (touches a→l, molette 1 = volume, molette 2 = 4/5/6) ?\n"
                                "Cliquez ensuite sur « Envoyer au clavier ».")) == QMessageBox.StandardButton.Yes:
            self.profile['layers'][0] = copy.deepcopy(config.FACTORY_LAYER)
            self.tabs.setCurrentIndex(0)
            self._refresh_all()

    # --- langue --------------------------------------------------------------
    def _language_changed(self, *_):
        setting = self.lang_combo.currentData()
        previous = self.profile.get('language', 'auto')
        if setting == previous:
            return
        if self.profile != self.saved:
            answer = QMessageBox.question(
                self, APP_NAME, tr("L'application va redémarrer pour changer de langue.\n"
                                   "Enregistrer d'abord les modifications en cours ?"),
                QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No
                | QMessageBox.StandardButton.Cancel)
            if answer == QMessageBox.StandardButton.Cancel:
                self.lang_combo.blockSignals(True)
                self.lang_combo.setCurrentIndex(self.lang_combo.findData(previous))
                self.lang_combo.blockSignals(False)
                return
            if answer == QMessageBox.StandardButton.Yes:
                self.profile['language'] = setting
                if not self._save():
                    return
        if self.profile == self.saved or self.profile.get('language') != setting:
            # On n'écrit que la langue, sans enregistrer les autres modifications
            if not save_language(setting):
                QMessageBox.critical(self, tr("Erreur"), tr("Impossible d'enregistrer la langue."))
                return
        restart_app(self)

    # --- fenêtre / barre des tâches ------------------------------------------
    def closeEvent(self, event):
        if self.really_quit or not QSystemTrayIcon.isSystemTrayAvailable():
            if self.profile != self.saved and QMessageBox.question(
                    self, APP_NAME, tr("Enregistrer les modifications ?")) == QMessageBox.StandardButton.Yes:
                self._save()
            event.accept()
            QApplication.quit()
            return
        event.ignore()
        self.hide()
        if self.tray and not self._hinted:
            self._hinted = True
            self.tray.showMessage(APP_NAME, tr("MiniKeyMapper reste actif dans la barre des tâches. "
                                  "Clic droit sur l'icône → Quitter pour le fermer."))


def url_site(url):
    """'https://www.google.be/search?q=x' -> 'google.be' (nom court pour une touche)."""
    from urllib.parse import urlsplit
    host = urlsplit(url if '://' in url else 'http://' + url).hostname or url
    return host[4:] if host.startswith('www.') else host


def without_labels(layers):
    if not layers:
        return layers
    return [[{k: v for k, v in a.items() if k != 'label'} for a in layer] for layer in layers]


def save_language(setting):
    """Écrit uniquement le réglage de langue dans le profil sur disque."""
    try:
        prof = config.load()
        prof['language'] = setting
        config.save(prof)
        return True
    except (OSError, ValueError):
        return False


def restart_app(win):
    """Relance l'appli (après un changement de langue) puis quitte celle-ci."""
    if getattr(sys, 'frozen', False):
        program, args = sys.executable, []
    else:
        program, args = sys.executable, [os.path.join(config.APP_DIR, 'MiniKeyMapper.pyw')]
    QProcess.startDetached(program, args + ['--restart'])
    win.really_quit = True
    win.saved = win.profile  # rien à demander à la fermeture : déjà traité
    win.close()
    QApplication.quit()


def install_qt_translations(app, lang):
    """Traduit les boutons standard de Qt (OK, Annuler, Oui, Non…)."""
    if lang != 'fr':
        return
    tr_ = QTranslator(app)
    for path in (QLibraryInfo.path(QLibraryInfo.LibraryPath.TranslationsPath),
                 os.path.join(BASE_PATH, 'PyQt6', 'Qt6', 'translations')):
        if tr_.load('qtbase_fr', path):
            app.installTranslator(tr_)
            return


def open_config_folder():
    """Ouvre le dossier du profil dans l'Explorateur (pour une sauvegarde, par exemple)."""
    folder = os.path.dirname(config.PROFILE_PATH)
    os.makedirs(folder, exist_ok=True)
    os.startfile(folder)


def autostart_command():
    if getattr(sys, 'frozen', False):
        return f'"{sys.executable}" --tray'
    pyw = os.path.join(os.path.dirname(sys.executable), 'pythonw.exe')
    script = os.path.join(config.APP_DIR, 'MiniKeyMapper.pyw')
    return f'"{pyw}" "{script}" --tray'


def autostart_enabled():
    import winreg
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, RUN_KEY) as k:
            winreg.QueryValueEx(k, APP_NAME)
            return True
    except OSError:
        return False


def set_autostart(enabled):
    import winreg
    with winreg.OpenKey(winreg.HKEY_CURRENT_USER, RUN_KEY, 0, winreg.KEY_SET_VALUE) as k:
        if enabled:
            winreg.SetValueEx(k, APP_NAME, 0, winreg.REG_SZ, autostart_command())
        else:
            try:
                winreg.DeleteValue(k, APP_NAME)
            except OSError:
                pass


def _sleep_ms(ms):
    import time
    time.sleep(ms / 1000)


def _quiet(fn):
    try:
        fn()
    except Exception:
        pass


def already_running(notify=True):
    """Si une instance tourne déjà, lui demande d'afficher sa fenêtre et renvoie True."""
    sock = QLocalSocket()
    sock.connectToServer(APP_NAME)
    if sock.waitForConnected(300):
        if notify:
            sock.write(b'show')
            sock.waitForBytesWritten(300)
        sock.disconnectFromServer()
        return True
    return False


def main():
    app = QApplication(sys.argv)
    app.setQuitOnLastWindowClosed(False)
    if '--restart' in sys.argv:
        # Redémarrage (changement de langue) : attendre que l'ancienne instance soit fermée
        for _ in range(50):
            if not already_running(notify=False):
                break
            _sleep_ms(100)
    # Une seule instance : deux hooks exécuteraient chaque action deux fois.
    if already_running():
        sys.exit(0)
    try:
        lang_setting = config.load().get('language', 'auto')
    except (OSError, ValueError):
        lang_setting = 'auto'
    i18n.set_language(i18n.resolve(lang_setting))
    install_qt_translations(app, i18n.language())
    QLocalServer.removeServer(APP_NAME)  # serveur orphelin après un plantage
    server = QLocalServer(app)
    server.listen(APP_NAME)
    signals = Signals()
    listener = TriggerListener(on_error=lambda a, ex: signals.error.emit(f"{a.get('value')} : {ex}"))
    win = MainWindow(listener)
    listener.start()
    threading.Thread(target=lambda: _quiet(apps.list_start_apps), daemon=True).start()

    tray = QSystemTrayIcon(QIcon(ICON_PATH) if os.path.exists(ICON_PATH) else app.windowIcon(), app)
    tray.setToolTip(APP_NAME)
    menu = QMenu()
    show = QAction(tr("Ouvrir la configuration"), menu); show.triggered.connect(lambda: (win.show(), win.raise_(), win.activateWindow()))
    active = QAction(tr("Actions PC actives"), menu, checkable=True); active.setChecked(True)
    active.toggled.connect(lambda on: setattr(listener, 'enabled', on))
    auto = QAction(tr("Lancer au démarrage de Windows"), menu, checkable=True)
    auto.setChecked(autostart_enabled())
    auto.toggled.connect(set_autostart)
    help_ = QAction(tr("Aide"), menu); help_.triggered.connect(lambda: HelpWindow.open())
    about = QAction(tr("À propos"), menu); about.triggered.connect(win._about)
    folder = QAction(tr("Ouvrir le dossier de configuration"), menu)
    folder.triggered.connect(open_config_folder)
    quit_ = QAction(tr("Quitter"), menu)

    def do_quit():
        win.really_quit = True
        win.close()
        QApplication.quit()
    quit_.triggered.connect(do_quit)
    for a in (show, active, auto, folder, help_, about):
        menu.addAction(a)
    menu.addSeparator(); menu.addAction(quit_)
    tray.setContextMenu(menu)
    tray.activated.connect(lambda r: show.trigger() if r == QSystemTrayIcon.ActivationReason.Trigger else None)
    tray.show()
    win.tray = tray
    signals.error.connect(lambda msg: tray.showMessage(APP_NAME, tr("Action échouée : {msg}", msg=msg),
                                                       QSystemTrayIcon.MessageIcon.Warning))

    server.newConnection.connect(lambda: (server.nextPendingConnection(), show.trigger()))

    if '--tray' not in sys.argv:
        win.show()
    code = app.exec()
    listener.stop()
    sys.exit(code)
