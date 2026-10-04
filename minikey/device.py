# MiniKeyMapper — Copyright (C) 2025-2026 les contributeurs de MiniKeyMapper
# SPDX-License-Identifier: GPL-3.0-or-later
"""Pilote de programmation du mini-clavier CH57x (VID 0x1189, PID 0x8842).

Protocole issu de la rétro-ingénierie du projet open source
kriomant/ch57x-keyboard-tool (modèle "k884x"), vérifié sur le matériel :

- Interface HID 0, page fournisseur 0xFF00, report ID 0x03, trames de 64 octets.
- Une affectation = une trame "bind" puis la séquence de fin
  [03 aa aa] [03 fd fe ff] [03 aa aa].
- Le clavier ne stocke que des frappes (jusqu'à 18 accords), une touche
  multimédia ou une action souris. Il ne sait pas relire sa configuration.
"""
import hid

from .layout import char_to_hid
from .i18n import tr

VENDOR_ID = 0x1189
PRODUCT_IDS = (0x8840, 0x8842)
REPORT_ID = 0x03

NUM_BUTTONS = 12
NUM_KNOBS = 2
NUM_LAYERS = 3

# Bits des modificateurs dans le rapport clavier HID
MODIFIERS = {
    'ctrl': 0x01, 'shift': 0x02, 'alt': 0x04, 'win': 0x08,
    'rctrl': 0x10, 'rshift': 0x20, 'ralt': 0x40, 'rwin': 0x80,
}
MODIFIER_ALIASES = {'control': 'ctrl', 'altgr': 'ralt', 'cmd': 'win', 'meta': 'win', 'super': 'win'}

# Codes d'usage HID (page 0x07). Ce sont des POSITIONS de touches (QWERTY US) :
# en AZERTY, le code 'a' produit un 'q'. Pour taper du texte, passer par l'appli PC.
KEY_CODES = {chr(ord('a') + i): 0x04 + i for i in range(26)}
KEY_CODES.update({str(n): 0x1e + (n - 1) for n in range(1, 10)})
KEY_CODES['0'] = 0x27
KEY_CODES.update({
    'enter': 0x28, 'return': 0x28, 'esc': 0x29, 'escape': 0x29, 'backspace': 0x2a,
    'tab': 0x2b, 'space': 0x2c, 'minus': 0x2d, 'equal': 0x2e, 'leftbracket': 0x2f,
    'rightbracket': 0x30, 'backslash': 0x31, 'semicolon': 0x33, 'quote': 0x34,
    'grave': 0x35, 'comma': 0x36, 'dot': 0x37, 'slash': 0x38, 'capslock': 0x39,
    'printscreen': 0x46, 'scrolllock': 0x47, 'pause': 0x48, 'insert': 0x49,
    'home': 0x4a, 'pageup': 0x4b, 'delete': 0x4c, 'del': 0x4c, 'end': 0x4d,
    'pagedown': 0x4e, 'right': 0x4f, 'left': 0x50, 'down': 0x51, 'up': 0x52,
    'numlock': 0x53, 'menu': 0x65, 'apps': 0x65,
})
KEY_CODES.update({f'f{n}': 0x3a + (n - 1) for n in range(1, 13)})
KEY_CODES.update({f'f{n}': 0x68 + (n - 13) for n in range(13, 25)})

MEDIA_CODES = {
    'brightnessup': 0x6f, 'brightnessdown': 0x70, 'next': 0xb5, 'previous': 0xb6,
    'prev': 0xb6, 'stop': 0xb7, 'play': 0xcd, 'mute': 0xe2, 'volumeup': 0xe9,
    'volumedown': 0xea, 'favorites': 0x182, 'calculator': 0x192, 'screenlock': 0x19e,
    'webhome': 0x223, 'webback': 0x224, 'webforward': 0x225,
}

MOUSE_BUTTONS = {'left': 0x01, 'right': 0x02, 'middle': 0x04}

# LED : un réglage par couche pour tout le clavier (pas de couleur par touche connue).
LED_MODES = {'off': 0, 'backlight': 1, 'shock': 2, 'shock2': 3, 'press': 4}
LED_COLORS = {'white': 0, 'red': 1, 'orange': 2, 'yellow': 3, 'green': 4, 'cyan': 5, 'blue': 6, 'purple': 7}


def led_code(mode, color=None):
    """Octet LED = (couleur << 4) | mode. Le blanc n'existe qu'en rétroéclairage (mode 5)."""
    if mode == 'off':
        # Vérifié sur le clavier 1189:8842 : 0x00 donne du blanc fixe (la référence le
        # donnait pour « éteint »), c'est 0x10 qui éteint.
        return 0x10
    c = LED_COLORS[color]
    if c == 0:
        if mode != 'backlight':
            raise ValueError(tr("le blanc n'est disponible qu'en rétroéclairage fixe"))
        return 5
    return (c << 4) | LED_MODES[mode]
KNOB_ACTIONS = ('ccw', 'press', 'cw')


class DeviceError(Exception):
    pass


# Noms pour les caractères qui servent de séparateurs dans la syntaxe
CHAR_ALIASES = {'plus': '+', 'comma': ',', 'virgule': ',', 'minus': '-'}


def parse_accord(text):
    """'ctrl+shift+a' -> (modificateurs, code).

    Les caractères simples sont traduits selon la disposition clavier Windows active
    (en AZERTY, 'a' donne la touche physique Q). Les noms (enter, f13, up...) et la
    forme brute <0x04> désignent directement une position HID.
    """
    mods, code = 0, 0
    if text.strip().endswith('+') or '++' in text.replace(' ', ''):
        raise ValueError(tr("accord incomplet : {t} (pour la touche +, écrire « plus »)", t=repr(text.strip())))
    for raw in text.split('+'):
        part = raw.strip()
        low = MODIFIER_ALIASES.get(part.lower(), part.lower())
        if not part:
            continue
        if low in MODIFIERS:
            mods |= MODIFIERS[low]
            continue
        if code:
            raise ValueError(tr("une seule touche non-modificatrice par accord : {t}", t=repr(text)))
        # plus/comma/minus désignent le CARACTÈRE (traduit selon la disposition), pas la
        # position QWERTY : en AZERTY, la position « comma » est la touche « ; ».
        if len(part) > 1 and low in KEY_CODES and low not in CHAR_ALIASES:
            code = KEY_CODES[low]
        elif low.startswith('<') and low.endswith('>'):
            code = int(low[1:-1], 0)
        else:
            ch = CHAR_ALIASES.get(low, part)
            if len(ch) != 1:
                raise ValueError(tr("touche inconnue : {t}", t=repr(part)))
            found = char_to_hid(ch if mods & MODIFIERS['shift'] == 0 else ch.lower())
            if not found:
                raise ValueError(tr("caractère impossible à taper sur cette disposition : {t}", t=repr(ch)))
            extra, code = found
            mods |= extra
    if not mods and not code:
        raise ValueError(tr("accord vide : {t}", t=repr(text)))
    return mods, code


def parse_sequence(text):
    """'ctrl+a, ctrl+c' -> liste d'accords (max 18)."""
    accords = [parse_accord(a) for a in text.split(',') if a.strip()]
    if not accords:
        raise ValueError(tr("séquence vide"))
    if len(accords) > 18:
        raise ValueError(tr("18 accords maximum"))
    return accords


def text_to_sequence(text):
    """Texte court -> accords, un par caractère (max 18). Pas de touches mortes (ê, ë...)."""
    if len(text) > 18:
        raise ValueError(tr("18 caractères maximum en mode clavier (utiliser le mode PC)"))
    accords = []
    for ch in text:
        found = char_to_hid(ch)
        if not found:
            raise ValueError(tr("caractère impossible à taper directement : {t} (utiliser le mode PC)", t=repr(ch)))
        accords.append(found)
    if not accords:
        raise ValueError(tr("texte vide"))
    return accords


def key_id(slot):
    """Index de slot (0-11 touches, 12-17 molettes) -> identifiant matériel.

    Molettes : 12+3*k+a avec a dans (ccw, press, cw), comme dans l'interface.
    """
    if 0 <= slot < NUM_BUTTONS:
        return slot + 1
    knob, action = divmod(slot - NUM_BUTTONS, 3)
    if 0 <= knob < NUM_KNOBS:
        return 16 + 3 * knob + action
    raise ValueError(f"slot invalide : {slot}")


def bind_frames(slot, layer, hw):
    """Trames à envoyer pour une action matérielle.

    hw = {'kind': 'keys', 'value': 'ctrl+c, ctrl+v', 'delay': 0}
       | {'kind': 'text', 'value': 'bonjour', 'delay': 0}
       | {'kind': 'media', 'value': 'volumeup'}
       | {'kind': 'mouse', 'value': 'left'|'right'|'middle'|'wheelup'|'wheeldown'}
    """
    if not 0 <= layer < NUM_LAYERS:
        raise ValueError("couche invalide")
    kid = key_id(slot)
    kind = hw['kind']
    head = [REPORT_ID, 0xfe, kid, layer + 1]
    frames = []
    if kind in ('keys', 'text'):
        accords = parse_sequence(hw['value']) if kind == 'keys' else text_to_sequence(hw['value'])
        n = 0 if len(accords) == 1 and accords[0][1] == 0 else len(accords)
        msg = head + [1, 0, 0, 0, 0, 0, n]
        for mods, code in accords:
            msg += [mods, code]
        frames.append(msg)
        delay = int(hw.get('delay') or 0)
        if delay:
            if delay > 6000:
                raise ValueError(tr("délai max 6000 ms"))
            frames.append(head + [5, delay & 0xff, delay >> 8])
    elif kind == 'media':
        code = MEDIA_CODES[hw['value'].lower()]
        frames.append(head + [2, 0, 0, 0, 0, 0, 0, code & 0xff, code >> 8])
    elif kind == 'mouse':
        v = hw['value'].lower()
        if v in MOUSE_BUTTONS:
            frames.append(head + [3, 0, 0, 0, 0, 0, 0x01, 0, MOUSE_BUTTONS[v]])
        elif v in ('wheelup', 'wheeldown'):
            frames.append(head + [3, 0, 0, 0, 0, 0, 0x03, 0, 0, 0, 0, 1 if v == 'wheelup' else 0xff])
        else:
            raise ValueError(f"action souris inconnue : {v!r}")
    else:
        raise ValueError(f"type d'action matérielle inconnu : {kind!r}")
    frames += [[REPORT_ID, 0xaa, 0xaa], [REPORT_ID, 0xfd, 0xfe, 0xff], [REPORT_ID, 0xaa, 0xaa]]
    return frames


def find_devices():
    return [d for d in hid.enumerate(VENDOR_ID)
            if d['product_id'] in PRODUCT_IDS and d['usage_page'] == 0xFF00]


class MiniKeyboard:
    def __init__(self):
        devs = find_devices()
        if not devs:
            raise DeviceError(tr("Mini-clavier CH57x introuvable (VID 1189). Est-il branché ?"))
        self.info = devs[0]
        self.dev = hid.device()
        try:
            self.dev.open_path(self.info['path'])
        except OSError as e:
            raise DeviceError(tr("Impossible d'ouvrir le clavier : {e}", e=e)) from e

    def close(self):
        self.dev.close()

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        self.close()

    def _send(self, frame):
        buf = bytes(frame) + bytes(65 - len(frame))  # report ID + 64 octets
        if self.dev.write(buf) < 0:
            raise DeviceError(tr("écriture refusée : {e}", e=self.dev.error()))

    def bind(self, slot, layer, hw):
        for frame in bind_frames(slot, layer, hw):
            self._send(frame)

    def set_led(self, layer, code):
        """Mode LED d'une couche (tout le clavier). code = led_code(mode, couleur)."""
        if not 0 <= layer < NUM_LAYERS:
            raise ValueError("couche invalide")
        self._send([REPORT_ID, 0xfe, 0xb0, layer + 1, 0x08, 0, 0, 0, 0, 0, 0x01, 0, code])
        self._send([REPORT_ID, 0xfd, 0xfe, 0xff])
