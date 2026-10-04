# MiniKeyMapper — Copyright (C) 2025-2026 les contributeurs de MiniKeyMapper
# SPDX-License-Identifier: GPL-3.0-or-later
"""Traductions FR/EN.

Le français est la langue source : tr("Texte français") renvoie la traduction anglaise
si la langue active est l'anglais, sinon le texte tel quel. Les variables se passent
par nom : tr("Couche {n}", n=2). tr() ne doit être appelé qu'au moment de l'affichage
(jamais au chargement d'un module), la langue étant fixée au démarrage de l'appli.
"""
import sys

from .i18n_en import EN

LANGUAGES = {'fr': 'Français', 'en': 'English'}
_lang = 'fr'
missing = set()  # textes sans traduction rencontrés (pour les tests)


def system_language():
    """Langue de l'interface Windows : 'fr' si français, sinon 'en'."""
    if sys.platform == 'win32':
        import ctypes
        lang_id = ctypes.windll.kernel32.GetUserDefaultUILanguage()
        return 'fr' if lang_id & 0x3ff == 0x0c else 'en'  # 0x0c = LANG_FRENCH
    return 'en'


def resolve(setting):
    """Réglage du profil ('auto', 'fr', 'en') -> langue effective."""
    return setting if setting in LANGUAGES else system_language()


def set_language(lang):
    global _lang
    _lang = lang if lang in LANGUAGES else 'fr'


def language():
    return _lang


def tr(text, **kw):
    if not text:
        return text
    if _lang == 'en':
        out = EN.get(text)
        if out is None:
            missing.add(text)
            out = text
    else:
        out = text
    return out.format(**kw) if kw else out
