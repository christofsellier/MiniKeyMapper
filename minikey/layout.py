# MiniKeyMapper — Copyright (C) 2025-2026 les contributeurs de MiniKeyMapper
# SPDX-License-Identifier: GPL-3.0-or-later
"""Traduction caractère -> position de touche HID selon la disposition Windows active.

Le clavier envoie des positions (QWERTY US). Pour qu'un raccourci saisi « ctrl+a »
produise bien Ctrl+A sur un PC AZERTY, on cherche quelle touche physique donne
le caractère dans la disposition courante (VkKeyScanW + MapVirtualKeyW).
"""
import sys

# Scan code (jeu 1) -> code d'usage HID, pour le bloc principal
SCAN_TO_HID = {
    0x02: 0x1e, 0x03: 0x1f, 0x04: 0x20, 0x05: 0x21, 0x06: 0x22, 0x07: 0x23,
    0x08: 0x24, 0x09: 0x25, 0x0a: 0x26, 0x0b: 0x27, 0x0c: 0x2d, 0x0d: 0x2e,
    0x10: 0x14, 0x11: 0x1a, 0x12: 0x08, 0x13: 0x15, 0x14: 0x17, 0x15: 0x1c,
    0x16: 0x18, 0x17: 0x0c, 0x18: 0x12, 0x19: 0x13, 0x1a: 0x2f, 0x1b: 0x30,
    0x1e: 0x04, 0x1f: 0x16, 0x20: 0x07, 0x21: 0x09, 0x22: 0x0a, 0x23: 0x0b,
    0x24: 0x0d, 0x25: 0x0e, 0x26: 0x0f, 0x27: 0x33, 0x28: 0x34, 0x29: 0x35,
    0x2b: 0x32, 0x2c: 0x1d, 0x2d: 0x1b, 0x2e: 0x06, 0x2f: 0x19, 0x30: 0x05,
    0x31: 0x11, 0x32: 0x10, 0x33: 0x36, 0x34: 0x37, 0x35: 0x38, 0x39: 0x2c,
    0x56: 0x64,
}

# Disposition QWERTY US, utilisée hors Windows ou si la recherche échoue
_US = "abcdefghijklmnopqrstuvwxyz1234567890"
_US_FALLBACK = {c: (0, 0x04 + i) for i, c in enumerate(_US[:26])}
_US_FALLBACK.update({c: (0, 0x1e + i) for i, c in enumerate(_US[26:])})
_US_FALLBACK.update({' ': (0, 0x2c), '-': (0, 0x2d), '=': (0, 0x2e), '[': (0, 0x2f),
                     ']': (0, 0x30), '\\': (0, 0x31), ';': (0, 0x33), "'": (0, 0x34),
                     '`': (0, 0x35), ',': (0, 0x36), '.': (0, 0x37), '/': (0, 0x38)})

SHIFT, CTRL, ALT = 0x02, 0x01, 0x04
RALT = 0x40


def char_to_hid(ch):
    """Renvoie (modificateurs HID, code HID) pour produire `ch`, ou None."""
    if sys.platform == 'win32':
        import ctypes
        user32 = ctypes.windll.user32
        res = user32.VkKeyScanW(ord(ch))
        if res != -1 and res & 0xffff != 0xffff:
            vk, state = res & 0xff, (res >> 8) & 0xff
            scan = user32.MapVirtualKeyW(vk, 0)  # MAPVK_VK_TO_VSC
            code = SCAN_TO_HID.get(scan)
            if code:
                mods = 0
                if state & 6 == 6:          # Ctrl+Alt = AltGr
                    mods |= RALT
                else:
                    if state & 2: mods |= CTRL
                    if state & 4: mods |= ALT
                if state & 1:
                    mods |= SHIFT
                return mods, code
    low = ch.lower()
    if low in _US_FALLBACK:
        mods, code = _US_FALLBACK[low]
        return (mods | SHIFT if ch != low else mods), code
    return None
