# MiniKeyMapper — Copyright (C) 2025-2026 les contributeurs de MiniKeyMapper
# SPDX-License-Identifier: GPL-3.0-or-later
"""Profil de configuration : 3 couches x 18 emplacements (12 touches + 2 molettes x 3).

Emplacement (slot) : 0-11 touches, puis molette 1 (12 gauche, 13 appui, 14 droite),
molette 2 (15, 16, 17).

Action d'un emplacement :
  {}                                                 non configuré (laissé tel quel)
  {"mode": "device", "kind": "keys"|"text"|"media"|"mouse", "value": ..., "delay": ms}
  {"mode": "pc", "kind": "text"|"shortcut"|"launch"|"url", "value": ...}

Une action "pc" est programmée dans le clavier sous forme d'une touche déclencheur
(F13-F24, éventuellement avec Ctrl/Shift) que l'appli intercepte.
"""
import json
import os
import sys

from . import device
from .i18n import tr

NUM_SLOTS = device.NUM_BUTTONS + 3 * device.NUM_KNOBS
NUM_LAYERS = device.NUM_LAYERS

if getattr(sys, 'frozen', False):
    APP_DIR = os.path.dirname(sys.executable)
else:
    APP_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
# Mode portable si un profil existe à côté de l'exe ; sinon %APPDATA%\MiniKeyMapper,
# qui reste accessible en écriture même si l'exe est installé dans Program Files.
PORTABLE_PATH = os.path.join(APP_DIR, 'profil.json')
USER_DIR = os.path.join(os.environ.get('APPDATA') or APP_DIR, 'MiniKeyMapper')
PROFILE_PATH = PORTABLE_PATH if os.path.exists(PORTABLE_PATH) else os.path.join(USER_DIR, 'profil.json')
LEGACY_PATH = os.path.join(APP_DIR, 'config.json')

# Réserve de déclencheurs. Pas d'Alt ni de Win : la touche F étant supprimée,
# Windows verrait un Alt/Win seul et ouvrirait le menu ou le menu Démarrer.
TRIGGER_POOL = [f'{m}f{n}' for m in ('', 'ctrl+', 'shift+', 'ctrl+shift+') for n in range(13, 25)]

DEVICE_KINDS = {'keys': 'Raccourci / séquence', 'text': 'Texte court (18 car.)',
                'media': 'Multimédia', 'mouse': 'Souris'}
PC_KINDS = {'text': 'Texte', 'shortcut': 'Raccourci', 'launch': 'Lancer un programme',
            'url': 'Ouvrir une URL'}

# Configuration d'usine relevée par capture (couche 1 uniquement)
FACTORY_LAYER = [{'mode': 'device', 'kind': 'keys', 'value': f'<0x{0x04 + i:02x}>'} for i in range(12)] + [
    {'mode': 'device', 'kind': 'media', 'value': 'volumedown'},
    {'mode': 'device', 'kind': 'media', 'value': 'mute'},
    {'mode': 'device', 'kind': 'media', 'value': 'volumeup'},
    {'mode': 'device', 'kind': 'keys', 'value': '<0x21>'},
    {'mode': 'device', 'kind': 'keys', 'value': '<0x22>'},
    {'mode': 'device', 'kind': 'keys', 'value': '<0x23>'},
]


def slot_name(slot):
    if slot < device.NUM_BUTTONS:
        return tr("Touche {n}", n=slot + 1)
    knob, action = divmod(slot - device.NUM_BUTTONS, 3)
    return tr("Molette {n}", n=knob + 1) + " – " + tr(('rotation gauche', 'appui', 'rotation droite')[action])


def empty_profile():
    return {'version': 2, 'layers': [[{} for _ in range(NUM_SLOTS)] for _ in range(NUM_LAYERS)],
            'triggers': {}, 'autostart_tray': True,
            'language': 'auto',  # 'auto' (langue de Windows), 'fr' ou 'en'
            'leds': [None] * NUM_LAYERS,  # par couche : {'mode':…, 'color':…} ou None = inchangé
            # Claviers RGB (514C:8850…) : par couche {'mode': 0–6, 'color': '#rrggbb',
            # 'keys': {'<slot>': '#rrggbb'}} ou None = inchangé
            'leds_rgb': [None] * NUM_LAYERS,
            'keyboard': None}  # dernier modèle détecté : 'rgb', 'classic' ou None


def _convert_legacy(entry):
    """Action de l'ancien main.py -> nouvelle action."""
    t, v = entry.get('type'), entry.get('value', '')
    if not t or not v:
        return {}
    if t in ('shortcut', 'manual shortcut'):
        try:
            device.parse_sequence(v)
            return {'mode': 'device', 'kind': 'keys', 'value': v}
        except ValueError:
            return {'mode': 'pc', 'kind': 'shortcut', 'value': v}
    if t in ('text', 'launch', 'url'):
        return {'mode': 'pc', 'kind': t, 'value': v}
    return {}


def load():
    if os.path.exists(PROFILE_PATH):
        with open(PROFILE_PATH, encoding='utf-8') as f:
            data = json.load(f)
        prof = empty_profile()
        prof.update(data)
        for layer in prof['layers']:
            layer.extend({} for _ in range(NUM_SLOTS - len(layer)))
        prof['leds'] = (list(prof.get('leds') or []) + [None] * NUM_LAYERS)[:NUM_LAYERS]
        prof['leds_rgb'] = (list(prof.get('leds_rgb') or []) + [None] * NUM_LAYERS)[:NUM_LAYERS]
        return prof
    prof = empty_profile()
    if os.path.exists(LEGACY_PATH):
        try:
            with open(LEGACY_PATH, encoding='utf-8') as f:
                legacy = json.load(f)
            if isinstance(legacy, list):
                prof['layers'][0] = [_convert_legacy(e) for e in legacy[:NUM_SLOTS]]
                prof['layers'][0] += [{} for _ in range(NUM_SLOTS - len(prof['layers'][0]))]
        except (OSError, ValueError):
            pass
    return prof


def save(prof):
    os.makedirs(os.path.dirname(PROFILE_PATH), exist_ok=True)
    tmp = PROFILE_PATH + '.tmp'
    with open(tmp, 'w', encoding='utf-8') as f:
        json.dump(prof, f, indent=2, ensure_ascii=False)
    os.replace(tmp, PROFILE_PATH)


def trigger_key(layer, slot):
    return f'{layer}:{slot}'


def assign_triggers(prof):
    """Attribue un déclencheur à chaque action PC. Renvoie {"couche:slot": "ctrl+f13"}."""
    pc_slots = [(l, s) for l in range(NUM_LAYERS) for s in range(NUM_SLOTS)
                if prof['layers'][l][s].get('mode') == 'pc']
    if len(pc_slots) > len(TRIGGER_POOL):
        raise ValueError(tr("Trop d'actions PC ({n}), maximum {max}", n=len(pc_slots), max=len(TRIGGER_POOL)))
    return {trigger_key(l, s): TRIGGER_POOL[i] for i, (l, s) in enumerate(pc_slots)}


def hardware_action(prof, triggers, layer, slot):
    """Action à écrire dans le clavier pour un emplacement, ou None s'il est vide."""
    a = prof['layers'][layer][slot]
    if a.get('mode') == 'device':
        return {'kind': a['kind'], 'value': a['value'], 'delay': a.get('delay', 0)}
    if a.get('mode') == 'pc':
        return {'kind': 'keys', 'value': triggers[trigger_key(layer, slot)]}
    return None


def validate(action):
    """Lève ValueError si l'action ne peut pas être programmée/exécutée."""
    if not action:
        return
    v = action.get('value', '')
    if not str(v).strip():
        raise ValueError(tr("valeur vide"))
    if action['mode'] == 'device':
        hw = {'kind': action['kind'], 'value': v, 'delay': action.get('delay', 0)}
        device.bind_frames(0, 0, hw)
    elif action['mode'] == 'pc' and action['kind'] == 'shortcut':
        keys = {k.strip().lower() for k in v.replace(',', '+').split('+')}
        if {'ctrl', 'alt'} <= keys and keys & {'del', 'delete', 'suppr'}:
            # Windows refuse Ctrl+Alt+Suppr simulé par un logiciel ; envoyé par le clavier, il marche
            raise ValueError(tr("Ctrl+Alt+Suppr ne fonctionne qu'en mode « Dans le clavier »"))
        import keyboard
        keyboard.parse_hotkey(v)


def rgb_colors(led):
    """16 couleurs à envoyer pour un réglage LED RGB de couche (touche > couche)."""
    base = led.get('color') or '#ffffff'
    keys = led.get('keys') or {}
    return [keys.get(str(i), base) for i in range(16)]
