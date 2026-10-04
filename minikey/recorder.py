# MiniKeyMapper — Copyright (C) 2025-2026 les contributeurs de MiniKeyMapper
# SPDX-License-Identifier: GPL-3.0-or-later
"""Enregistrement d'une combinaison de touches, y compris celles déjà prises par Windows
ou une autre appli (Greenshot, prise vocale…).

Un hook clavier bas niveau (WH_KEYBOARD_LL) passe avant RegisterHotKey : pendant
l'enregistrement, toutes les frappes sont capturées et bloquées, donc la fonction
d'origine ne se déclenche pas. Le hook est retiré dès que toutes les touches sont
relâchées, ou au bout de 15 s. (Ctrl+Alt+Suppr ne peut jamais être capturé.)
"""
import ctypes
from ctypes import wintypes

from PyQt6.QtCore import QObject, QTimer, pyqtSignal

from .i18n import tr

_u32 = ctypes.WinDLL('user32', use_last_error=True)
_k32 = ctypes.WinDLL('kernel32', use_last_error=True)

WH_KEYBOARD_LL = 13
WM_KEYDOWN, WM_SYSKEYDOWN = 0x0100, 0x0104
TIMEOUT_MS = 15000


class KBDLLHOOKSTRUCT(ctypes.Structure):
    _fields_ = (('vkCode', wintypes.DWORD), ('scanCode', wintypes.DWORD), ('flags', wintypes.DWORD),
                ('time', wintypes.DWORD), ('dwExtraInfo', ctypes.c_size_t))


HOOKPROC = ctypes.WINFUNCTYPE(ctypes.c_ssize_t, ctypes.c_int, wintypes.WPARAM, wintypes.LPARAM)
_u32.SetWindowsHookExW.argtypes = (ctypes.c_int, HOOKPROC, wintypes.HINSTANCE, wintypes.DWORD)
_u32.SetWindowsHookExW.restype = wintypes.HHOOK
_u32.CallNextHookEx.argtypes = (wintypes.HHOOK, ctypes.c_int, wintypes.WPARAM, wintypes.LPARAM)
_u32.CallNextHookEx.restype = ctypes.c_ssize_t
_u32.UnhookWindowsHookEx.argtypes = (wintypes.HHOOK,)
_k32.GetModuleHandleW.restype = wintypes.HMODULE

MODIFIER_VKS = {
    0x11: 'ctrl', 0xA2: 'ctrl', 0xA3: 'ctrl',
    0x10: 'shift', 0xA0: 'shift', 0xA1: 'shift',
    0x12: 'alt', 0xA4: 'alt', 0xA5: 'alt',
    0x5B: 'win', 0x5C: 'win',
}
MODIFIER_ORDER = ('ctrl', 'alt', 'shift', 'win')

NAMED_VKS = {
    0x08: 'backspace', 0x09: 'tab', 0x0D: 'enter', 0x13: 'pause', 0x14: 'capslock',
    0x1B: 'esc', 0x20: 'space', 0x21: 'pageup', 0x22: 'pagedown', 0x23: 'end',
    0x24: 'home', 0x25: 'left', 0x26: 'up', 0x27: 'right', 0x28: 'down',
    0x2C: 'printscreen', 0x2D: 'insert', 0x2E: 'delete', 0x5D: 'menu',
    0x90: 'numlock', 0x91: 'scrolllock',
}
NAMED_VKS.update({0x70 + i: f'f{i + 1}' for i in range(24)})
CHAR_NAMES = {'+': 'plus', ',': 'comma'}


def vk_to_name(vk):
    """Nom de touche dans la syntaxe de l'appli, ou None si non supportée."""
    if vk in NAMED_VKS:
        return NAMED_VKS[vk]
    ch = _u32.MapVirtualKeyW(vk, 2) & 0xFFFF  # MAPVK_VK_TO_CHAR (caractère non shifté)
    if not ch:
        return None
    ch = chr(ch).lower()
    return CHAR_NAMES.get(ch, ch)


class HotkeyRecorder(QObject):
    """Capture une combinaison. Émet `finished(texte)` ; texte vide si annulé."""

    finished = pyqtSignal(str)

    def __init__(self, parent=None):
        super().__init__(parent)
        self._hook = None
        self._proc = HOOKPROC(self._on_key)  # référence gardée : sinon le GC la libère
        self._timer = QTimer(self, singleShot=True, interval=TIMEOUT_MS)
        self._timer.timeout.connect(self.cancel)

    @property
    def active(self):
        return self._hook is not None

    def start(self):
        if self._hook:
            return
        self._down, self._mods, self._key = set(), set(), None
        self._hook = _u32.SetWindowsHookExW(WH_KEYBOARD_LL, self._proc, _k32.GetModuleHandleW(None), 0)
        if not self._hook:
            raise OSError(tr("impossible d'installer le hook clavier ({e})", e=ctypes.get_last_error()))
        self._timer.start()

    def cancel(self):
        self._stop()
        self.finished.emit('')

    def _stop(self):
        self._timer.stop()
        if self._hook:
            _u32.UnhookWindowsHookEx(self._hook)
            self._hook = None

    def _on_key(self, n_code, w_param, l_param):
        if n_code != 0 or not self._hook:
            return _u32.CallNextHookEx(None, n_code, w_param, l_param)
        try:
            vk = ctypes.cast(l_param, ctypes.POINTER(KBDLLHOOKSTRUCT)).contents.vkCode
            if w_param in (WM_KEYDOWN, WM_SYSKEYDOWN):
                if vk not in self._down:
                    self._down.add(vk)
                    if vk in MODIFIER_VKS:
                        self._mods.add(MODIFIER_VKS[vk])
                    else:
                        name = vk_to_name(vk)
                        if name:
                            self._key = name
            else:
                self._down.discard(vk)
                if not self._down and (self._mods or self._key):
                    QTimer.singleShot(0, self._finish)  # hors du hook : rester rapide ici
            return 1  # bloquée : n'atteint ni Windows ni les autres applis
        except Exception:
            return _u32.CallNextHookEx(None, n_code, w_param, l_param)

    def _finish(self):
        if not self._hook:
            return
        self._stop()
        parts = [m for m in MODIFIER_ORDER if m in self._mods]
        if self._key:
            parts.append(self._key)
        self.finished.emit('+'.join(parts))
