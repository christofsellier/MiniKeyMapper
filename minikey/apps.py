# MiniKeyMapper — Copyright (C) 2025-2026 les contributeurs de MiniKeyMapper
# SPDX-License-Identifier: GPL-3.0-or-later
"""Lancement de programmes, y compris les applis du Microsoft Store (Teams…).

Les applis du Store vivent dans C:\\Program Files\\WindowsApps\\<Nom>_<Version>_<Arch>__<Éditeur>,
un chemin qui change à chaque mise à jour. On les lance par leur identifiant stable :
shell:AppsFolder\\<Nom>_<Éditeur>!<App>.
"""
import json
import os
import re
import subprocess

APPS_PREFIX = 'shell:AppsFolder\\'
_cache = None

# Dossier de paquet : Nom_Version_Arch_[Ressource]_IdÉditeur
_PKG_RE = re.compile(r'[\\/]WindowsApps[\\/]([^\\/_]+)_[^\\/_]+_[^\\/_]*_[^\\/_]*_([a-z0-9]{13})[\\/]', re.I)


def list_start_apps(refresh=False):
    """[(nom, AppID)] des applis du menu Démarrer (Store et classiques)."""
    global _cache
    if _cache is None or refresh:
        cmd = ['powershell', '-NoProfile', '-Command',
               '[Console]::OutputEncoding=[Text.Encoding]::UTF8; Get-StartApps | ConvertTo-Json -Compress']
        out = subprocess.run(cmd, capture_output=True, timeout=20,
                             creationflags=subprocess.CREATE_NO_WINDOW).stdout.decode('utf-8', 'replace')
        data = json.loads(out or '[]')
        if isinstance(data, dict):
            data = [data]
        _cache = sorted(((d['Name'], d['AppID']) for d in data), key=lambda x: x[0].lower())
    return _cache


def store_app_id(path):
    """Chemin d'exe dans WindowsApps -> 'shell:AppsFolder\\<AppID>', ou None."""
    m = _PKG_RE.search(path)
    if not m:
        return None
    family = f'{m.group(1)}_{m.group(2)}'.lower()
    for name, app_id in list_start_apps():
        if app_id.lower().startswith(family + '!'):
            return APPS_PREFIX + app_id
    return None


def display_name(value):
    if value.startswith(APPS_PREFIX):
        app_id = value[len(APPS_PREFIX):]
        for name, aid in (_cache or []):
            if aid == app_id:
                return name
        return app_id.split('!')[-1]
    return os.path.basename(value)


def launch(value):
    if value.startswith(APPS_PREFIX) or os.path.exists(value):
        os.startfile(value)
        return
    # Ancien chemin WindowsApps devenu invalide après une mise à jour de l'appli
    app = store_app_id(value)
    if app:
        os.startfile(app)
        return
    subprocess.Popen(value, shell=True)
