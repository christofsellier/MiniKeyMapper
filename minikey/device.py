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
# Identifiants USB (VID, PID) reconnus. 514C:8850 : variante vendue sous le même
# boîtier (12 touches + 2 molettes), même structure USB (interface 0 fournisseur,
# interface 1 clavier/souris/multimédia). Protocole supposé identique : À VÉRIFIER.
SUPPORTED_IDS = tuple((VENDOR_ID, pid) for pid in PRODUCT_IDS) + (
    (0x514C, 0x8850),
)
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
# Molette : (sens, modificateur). Zoom = Ctrl + molette.
MOUSE_WHEEL = {'wheelup': (0x01, None), 'wheeldown': (0xff, None),
               'zoomin': (0x01, 'ctrl'), 'zoomout': (0xff, 'ctrl')}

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
       | {'kind': 'mouse', 'value': 'left'|'right'|'middle'|'wheelup'|'wheeldown'|'zoomin'|'zoomout'}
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
        elif v in MOUSE_WHEEL:
            # 03 <modificateur> 00 00 00 <cran> (format k884x de ch57x-keyboard-tool)
            delta, mod = MOUSE_WHEEL[v]
            frames.append(head + [3, 0, 0, 0, 0, 0, 0x03, MODIFIERS[mod] if mod else 0, 0, 0, 0, delta])
        else:
            raise ValueError(f"action souris inconnue : {v!r}")
    else:
        raise ValueError(f"type d'action matérielle inconnu : {kind!r}")
    frames += [[REPORT_ID, 0xaa, 0xaa], [REPORT_ID, 0xfd, 0xfe, 0xff], [REPORT_ID, 0xaa, 0xaa]]
    return frames


# --- Modèles récents (réponse à 03 fb fb fb avec une version > 9), ex. 514C:8850 ---
# Retrouvé dans MINI_KEYBOARD.exe puis vérifié sur le clavier 514C:8850 (type 0x0C,
# sous-type 2, version 0x0B) : relecture 03 fa, affectation de la touche 1 vérifiée.
#
# Affectation : 03 fd <id> <couche+1> <type> 01 <nb> 00 00 <entrées de 3 octets…>
#   puis UNE trame de fin 03 fd fe ff après toutes les affectations.
# - id : touches 1–12 ; molette 1 = 16–18, molette 2 = 13–15 (gauche/appui/droite)
# - type 1 clavier : chaque entrée = <code> 00 00 ; les modificateurs sont des codes à
#   part (f1 Ctrl, f2 Shift, f3 Alt, f4 Win, f5–f8 les mêmes à droite) placés avant
#   la touche qu'ils modifient. 18 entrées au maximum.
# LED : 03 fe b0 <couche 0–2> <mode> puis 16 couleurs R G B (positions 1–12 = touches,
#   vérifié ; 13–16 sans effet connu). Relecture : 03 fa b0 <couche> -> 03 fa <mode> <48 octets>.
#   Pas de trame de fin pour les LED seules (comme le logiciel d'origine).
# Multimédia : type 2, 02 octets, code (relevé, codes < 0x100).
# Souris : type 3 (relevé). Les délais de ce format ne sont pas encore connus.
V2_MODIFIER_CODES = [  # bit HID -> code d'entrée
    (0x01, 0xf1), (0x02, 0xf2), (0x04, 0xf3), (0x08, 0xf4),
    (0x10, 0xf5), (0x20, 0xf6), (0x40, 0xf7), (0x80, 0xf8),
]
V2_MAX_ENTRIES = 18
V2_END = [REPORT_ID, 0xfd, 0xfe, 0xff]

# Modes LED RGB, vérifiés sur le clavier 514C:8850. True = utilise les couleurs choisies.
RGB_LED_MODES = {
    0: ("Éteintes", False),
    1: ("Couleur fixe", True),
    2: ("Flash de la touche pressée", True),
    3: ("Onde autour de la touche pressée", True),
    4: ("Chenillard RGB (automatique)", False),
    5: ("Vague RGB par colonne (automatique)", False),
    6: ("Couleurs fixes par rangée (automatique)", False),
}
RGB_LED_POSITIONS = 16


def rgb_led_frame(layer, mode, colors):
    """colors : 16 chaînes '#rrggbb' (position 1 = touche 1)."""
    if not 0 <= layer < NUM_LAYERS:
        raise ValueError("couche invalide")
    if mode not in RGB_LED_MODES:
        raise ValueError(f"mode LED inconnu : {mode!r}")
    if len(colors) != RGB_LED_POSITIONS:
        raise ValueError("16 couleurs attendues")
    data = b''.join(bytes.fromhex(c.lstrip('#')) for c in colors)
    return [REPORT_ID, 0xfe, 0xb0, layer, mode] + list(data)


def key_id_v2(slot):
    """Touches 1–12 ; molettes : la molette 1 (en haut) est 16–18, la molette 2 est 13–15
    (constaté sur le clavier 514C:8850 : l'ordre des molettes est inversé)."""
    if 0 <= slot < NUM_BUTTONS:
        return slot + 1
    knob, action = divmod(slot - NUM_BUTTONS, 3)
    if 0 <= knob < NUM_KNOBS:
        return 13 + 3 * (NUM_KNOBS - 1 - knob) + action
    raise ValueError(f"slot invalide : {slot}")


def bind_frames_v2(slot, layer, hw):
    """Trame d'affectation au format des modèles récents (sans la trame de fin)."""
    if not 0 <= layer < NUM_LAYERS:
        raise ValueError("couche invalide")
    kind = hw['kind']
    if kind == 'media':
        # Relevé sur une config écrite par MINI_KEYBOARD.exe (Volume−, Muet, Volume+, Lecture) :
        # 03 fd <id> <couche> 02 01 02 00 00 <code poids faible> <poids fort>.
        # Seuls les codes < 0x100 ont été relevés ; les autres restent refusés par prudence.
        code = MEDIA_CODES[hw['value'].lower()]
        if code > 0xff:
            raise DeviceError(tr("Cette touche multimédia n'est pas encore prise en charge par ce "
                                 "modèle de clavier. Utiliser le mode PC."))
        return [[REPORT_ID, 0xfd, key_id_v2(slot), layer + 1, 2, 1, 2, 0, 0, code & 0xff, code >> 8]]
    if kind == 'mouse':
        # Relevé sur une config écrite par MINI_KEYBOARD.exe : type 3, 4 entrées de 3 octets
        # puis la molette : <modif f1–f4> 00 00 <boutons> 00 00 <X> 00 00 <Y> 00 00 <molette>.
        v = hw['value'].lower()
        msg = [REPORT_ID, 0xfd, key_id_v2(slot), layer + 1, 3, 1, 4, 0, 0] + [0] * 13
        if v in MOUSE_BUTTONS:
            msg[12] = MOUSE_BUTTONS[v]
        elif v in MOUSE_WHEEL:
            delta, mod = MOUSE_WHEEL[v]
            msg[21] = delta
            if mod:  # relevé : Ctrl + molette = f1 dans la 1re entrée
                msg[9] = dict((b, c) for b, c in V2_MODIFIER_CODES)[MODIFIERS[mod]]
        else:
            raise ValueError(f"action souris inconnue : {v!r}")
        return [msg]
    if kind not in ('keys', 'text'):
        raise ValueError(f"type d'action matérielle inconnu : {kind!r}")
    if int(hw.get('delay') or 0):
        raise DeviceError(tr("Ce modèle de clavier ne prend pas encore en charge les délais."))
    accords = parse_sequence(hw['value']) if kind == 'keys' else text_to_sequence(hw['value'])
    entries = []
    for mods, code in accords:
        entries += [c for bit, c in V2_MODIFIER_CODES if mods & bit]
        if code:
            entries.append(code)
    if len(entries) > V2_MAX_ENTRIES:
        raise ValueError(tr("trop long pour ce clavier : {n} frappes (modificateurs compris), "
                            "18 maximum", n=len(entries)))
    msg = [REPORT_ID, 0xfd, key_id_v2(slot), layer + 1, 1, 1, len(entries), 0, 0]
    for code in entries:
        msg += [code, 0, 0]
    return [msg]


def find_devices():
    return [d for d in hid.enumerate()
            if (d['vendor_id'], d['product_id']) in SUPPORTED_IDS
            and d['usage_page'] == 0xFF00]


def detect_kind():
    """'rgb', 'classic' ou None (pas de clavier / pas de réponse). Ouvre et referme le clavier."""
    if not find_devices():
        return None
    try:
        with MiniKeyboard() as kb:
            return kb.kind if kb.model else None
    except (DeviceError, OSError):
        return None


class MiniKeyboard:
    def __init__(self):
        devs = find_devices()
        if not devs:
            raise DeviceError(tr("Mini-clavier CH57x introuvable (USB {ids}). Est-il branché ?",
                                  ids=", ".join(f"{v:04X}:{p:04X}" for v, p in SUPPORTED_IDS)))
        self.info = devs[0]
        self.dev = hid.device()
        try:
            self.dev.open_path(self.info['path'])
        except OSError as e:
            raise DeviceError(tr("Impossible d'ouvrir le clavier : {e}", e=e)) from e
        self.model = self._query_model()
        # Les claviers qui répondent avec une version > 9 utilisent le format récent.
        self.v2 = bool(self.model) and self.model[2] > 9
        self._pending_end = False

    def _query_model(self):
        """(type, sous-type, version) annoncés par le clavier, ou None s'il ne répond pas."""
        try:
            self._send([REPORT_ID, 0xfb, 0xfb, 0xfb])
            rep = self.dev.read(64, 1000)
        except (OSError, DeviceError):
            return None
        if len(rep) >= 5 and rep[0] == REPORT_ID and rep[1] == 0xfb:
            return tuple(rep[2:5])
        return None

    def frames(self, slot, layer, hw):
        """Trames d'une affectation pour CE clavier (valide sans rien envoyer)."""
        if self.v2:
            return bind_frames_v2(slot, layer, hw)
        return bind_frames(slot, layer, hw)

    @property
    def kind(self):
        """'rgb' (modèles récents, LED par touche) ou 'classic'."""
        return 'rgb' if self.v2 else 'classic'

    def set_led_rgb(self, layer, mode, colors):
        if not self.v2:
            raise DeviceError(tr("Ce clavier ne gère pas les couleurs par touche."))
        self._send(rgb_led_frame(layer, mode, colors))

    def finish(self):
        """Trame de fin, à envoyer une fois après toutes les affectations (modèles récents)."""
        if self._pending_end:
            self._send(V2_END)
            self._pending_end = False

    def close(self):
        try:
            self.finish()
        finally:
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
        for frame in self.frames(slot, layer, hw):
            self._send(frame)
        if self.v2:
            self._pending_end = True

    def set_led(self, layer, code):
        """Mode LED d'une couche (tout le clavier). code = led_code(mode, couleur)."""
        if not 0 <= layer < NUM_LAYERS:
            raise ValueError("couche invalide")
        if self.v2:
            raise DeviceError(tr("Le réglage des LED de ce modèle de clavier n'est pas encore pris en charge."))
        self._send([REPORT_ID, 0xfe, 0xb0, layer + 1, 0x08, 0, 0, 0, 0, 0, 0x01, 0, code])
        self._send([REPORT_ID, 0xfd, 0xfe, 0xff])
