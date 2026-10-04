# MiniKeyMapper — Copyright (C) 2025-2026 les contributeurs de MiniKeyMapper
# SPDX-License-Identifier: GPL-3.0-or-later
"""Écoute globale des touches déclencheur (F13-F24) et exécution des actions PC."""
import ctypes
import os
import queue
import subprocess
import threading
import time
import webbrowser
from ctypes import wintypes

import keyboard

from . import apps
from .i18n import tr

TRIGGER_KEYS = {f'f{n}' for n in range(13, 25)}


def run_action(action):
    kind, value = action['kind'], action['value']
    if kind in ('text', 'shortcut'):
        _wait_modifiers_released()
    if kind == 'text':
        if action.get('method') == 'type':
            type_text(value)
        else:
            paste_text(value)
    elif kind == 'shortcut':
        keyboard.send(value)
    elif kind == 'launch':
        apps.launch(value)
    elif kind == 'url':
        webbrowser.open(value)


# --- Saisie de texte (Windows) -------------------------------------------------
# keyboard.write envoie un SendInput par caractère : les applis modernes (Bloc-notes
# de Windows 11…) perdent ou doublent alors des caractères. On colle via le
# presse-papiers, ou on tape tout le texte en un seul SendInput.

_u32 = ctypes.WinDLL('user32', use_last_error=True)
_k32 = ctypes.WinDLL('kernel32', use_last_error=True)
_u32.GetClipboardData.restype = wintypes.HANDLE
_u32.SetClipboardData.argtypes = (wintypes.UINT, wintypes.HANDLE)
_u32.SetClipboardData.restype = wintypes.HANDLE
_k32.GlobalAlloc.restype = wintypes.HGLOBAL
_k32.GlobalAlloc.argtypes = (wintypes.UINT, ctypes.c_size_t)
_k32.GlobalLock.restype = ctypes.c_void_p
_k32.GlobalLock.argtypes = (wintypes.HGLOBAL,)
_k32.GlobalUnlock.argtypes = (wintypes.HGLOBAL,)
CF_UNICODETEXT, GMEM_MOVEABLE = 13, 0x0002


def _open_clipboard():
    for _ in range(20):  # une autre appli peut le tenir ouvert un instant
        if _u32.OpenClipboard(None):
            return True
        time.sleep(0.02)
    return False


def _get_clipboard_text():
    if not _open_clipboard():
        return None
    try:
        h = _u32.GetClipboardData(CF_UNICODETEXT)
        if not h:
            return None
        p = _k32.GlobalLock(h)
        try:
            return ctypes.wstring_at(p)
        finally:
            _k32.GlobalUnlock(h)
    finally:
        _u32.CloseClipboard()


def _set_clipboard_text(text):
    data = ctypes.create_unicode_buffer(text)
    size = ctypes.sizeof(data)
    if not _open_clipboard():
        raise OSError(tr("presse-papiers indisponible"))
    try:
        _u32.EmptyClipboard()
        h = _k32.GlobalAlloc(GMEM_MOVEABLE, size)
        p = _k32.GlobalLock(h)
        ctypes.memmove(p, data, size)
        _k32.GlobalUnlock(h)
        if not _u32.SetClipboardData(CF_UNICODETEXT, h):
            raise OSError(tr("écriture du presse-papiers refusée"))
    finally:
        _u32.CloseClipboard()


def paste_text(text):
    """Colle le texte puis restaure le texte précédent du presse-papiers."""
    previous = _get_clipboard_text()
    _set_clipboard_text(text)
    keyboard.send('ctrl+v')
    time.sleep(0.3)  # laisser l'appli lire le presse-papiers avant de le restaurer
    if previous is not None:
        _set_clipboard_text(previous)


class _KEYBDINPUT(ctypes.Structure):
    _fields_ = (('wVk', wintypes.WORD), ('wScan', wintypes.WORD), ('dwFlags', wintypes.DWORD),
                ('time', wintypes.DWORD), ('dwExtraInfo', ctypes.c_size_t))


class _INPUT(ctypes.Structure):
    class _U(ctypes.Union):
        # MOUSEINPUT est la plus grande structure de l'union : on réserve sa taille
        _fields_ = (('ki', _KEYBDINPUT), ('pad', ctypes.c_byte * 32))
    _fields_ = (('type', wintypes.DWORD), ('u', _U))


def type_text(text):
    """Tape le texte en Unicode, en un seul SendInput (pas d'entrelacement possible)."""
    KEYEVENTF_UNICODE, KEYEVENTF_KEYUP, VK_RETURN = 0x0004, 0x0002, 0x0D
    events = []
    for ch in text.replace('\r\n', '\n'):
        if ch == '\n':
            events += [(VK_RETURN, 0, 0), (VK_RETURN, 0, KEYEVENTF_KEYUP)]
            continue
        units = ch.encode('utf-16-le')
        for i in range(0, len(units), 2):
            code = int.from_bytes(units[i:i + 2], 'little')
            events += [(0, code, KEYEVENTF_UNICODE), (0, code, KEYEVENTF_UNICODE | KEYEVENTF_KEYUP)]
    inputs = (_INPUT * len(events))()
    for inp, (vk, scan, flags) in zip(inputs, events):
        inp.type = 1  # INPUT_KEYBOARD
        inp.u.ki = _KEYBDINPUT(vk, scan, flags, 0, 0)
    if events and _u32.SendInput(len(events), inputs, ctypes.sizeof(_INPUT)) != len(events):
        raise OSError(f"SendInput a échoué ({ctypes.get_last_error()})")


def _wait_modifiers_released(timeout=0.5):
    # Le clavier relâche Ctrl/Shift juste après la touche F : on attend pour
    # que le texte tapé ne soit pas combiné avec eux.
    end = time.time() + timeout
    while time.time() < end and any(keyboard.is_pressed(m) for m in ('ctrl', 'shift', 'alt')):
        time.sleep(0.01)


class TriggerListener:
    """Intercepte les déclencheurs, les retire du flux clavier et exécute l'action associée.

    actions_by_trigger : {"ctrl+f13": action PC}
    """

    def __init__(self, on_error=None):
        self.actions_by_trigger = {}
        self.enabled = True
        self.on_error = on_error
        self._queue = queue.Queue()
        self._down = set()
        self._hook = None
        threading.Thread(target=self._worker, daemon=True).start()

    def set_mapping(self, actions_by_trigger):
        self.actions_by_trigger = dict(actions_by_trigger)

    def start(self):
        if self._hook is None:
            self._hook = keyboard.hook(self._on_event, suppress=True)

    def stop(self):
        if self._hook is not None:
            keyboard.unhook(self._hook)
            self._hook = None

    def _on_event(self, e):
        # Appelé dans le hook bas niveau de Windows : rester très rapide.
        name = (e.name or '').lower()
        if name not in TRIGGER_KEYS or not self.enabled:
            return True
        if e.event_type == keyboard.KEY_UP:
            if name in self._down:  # on ne supprime que ce qu'on a intercepté
                self._down.discard(name)
                return False
            return True
        if name in self._down:  # répétition automatique
            return False
        mods = ''
        if keyboard.is_pressed('ctrl'):
            mods += 'ctrl+'
        if keyboard.is_pressed('shift'):
            mods += 'shift+'
        action = self.actions_by_trigger.get(mods + name)
        if action is None:
            return True  # déclencheur inconnu : on le laisse passer
        self._down.add(name)
        self._queue.put(action)
        return False

    def _worker(self):
        while True:
            action = self._queue.get()
            try:
                run_action(action)
            except Exception as ex:
                if self.on_error:
                    self.on_error(action, ex)
