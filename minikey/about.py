# MiniKeyMapper — Copyright (C) 2025-2026 les contributeurs de MiniKeyMapper
# SPDX-License-Identifier: GPL-3.0-or-later
"""Fenêtre « À propos » : version, licence GPL v3, remerciements et composants tiers."""
import os
import sys

from PyQt6.QtCore import QT_VERSION_STR, PYQT_VERSION_STR, Qt
from PyQt6.QtGui import QFont, QIcon
from PyQt6.QtWidgets import (QDialog, QDialogButtonBox, QHBoxLayout, QLabel, QPlainTextEdit,
                             QPushButton, QTextBrowser, QVBoxLayout)

from . import i18n
from .i18n import tr

APP_NAME = 'MiniKeyMapper'
APP_VERSION = '2.2'
# Titulaire du droit d'auteur : à remplacer par un nom ou une société si souhaité.
COPYRIGHT = "2025-2026 les contributeurs de MiniKeyMapper"
COPYRIGHT_EN = "2025-2026 the MiniKeyMapper contributors"
SOURCE_ZIP = f"MiniKeyMapper-{APP_VERSION}-source.zip"
REFERENCE_URL = 'https://github.com/kriomant/ch57x-keyboard-tool'
GPL_URL = 'https://www.gnu.org/licenses/gpl-3.0.html'


def _third_party():
    py = sys.version.split()[0]
    return [
        (f"Python {py}", "PSF License", "Python Software Foundation"),
        (f"Qt {QT_VERSION_STR}", "LGPL v3", "The Qt Company"),
        (f"PyQt6 {PYQT_VERSION_STR}", "GPL v3", "Riverbank Computing"),
        ("keyboard 0.13", "MIT", "BoppreH"),
        ("hidapi 0.14", "BSD / GPL v3", "Pavol Rusnak, Alan Ott, Signal 11 Software"),
        ("PyInstaller 6.13", "GPL v2+ avec exception" if i18n.language() == 'fr' else "GPL v2+ with exception",
         "PyInstaller Development Team"),
    ]


def about_html(base_path):
    fr = i18n.language() == 'fr'
    rows = ''.join(f"<tr><td>{n}</td><td>{l}</td><td>{a}</td></tr>" for n, l, a in _third_party())
    if fr:
        body = f"""
<p>Logiciel de configuration pour mini-clavier CH57x (12 touches et 2 molettes, USB 1189:8842, et modèle à LED RGB 514C:8850).</p>
<p>Copyright © {COPYRIGHT}</p>
<p>Ce programme est un <b>logiciel libre</b> : vous pouvez le redistribuer et/ou le modifier selon les termes
de la <a href="{GPL_URL}">Licence publique générale GNU</a> (GPL) publiée par la Free Software Foundation,
version 3 de la licence, ou (à votre choix) toute version ultérieure.</p>
<p>Ce programme est distribué dans l'espoir qu'il sera utile, mais <b>SANS AUCUNE GARANTIE</b>, sans même la
garantie implicite de QUALITÉ MARCHANDE ou d'ADÉQUATION À UN USAGE PARTICULIER. Consultez la licence pour plus
de détails (bouton « Voir la licence »).</p>
<p><b>Code source</b> : fourni avec le programme ({SOURCE_ZIP}).</p>
<h3>Remerciements</h3>
<p>Le format de programmation du clavier a été établi d'après le projet
<a href="{REFERENCE_URL}">ch57x-keyboard-tool</a> de Mikhail Trishchenkov (kriomant), sous licence MIT,
puis vérifié et complété sur le matériel. Voir « Avis tiers ».</p>
<p><i>MiniKeyMapper est un projet indépendant, sans lien avec le fabricant du mini-clavier ni avec l'éditeur
du logiciel fourni avec celui-ci.</i></p>
<h3>Composants tiers</h3>
<table cellpadding="3"><tr><th align="left">Composant</th><th align="left">Licence</th>
<th align="left">Auteur</th></tr>{rows}</table>"""
    else:
        body = f"""
<p>Configuration software for the CH57x mini keyboard (12 keys and 2 knobs, USB 1189:8842, and the RGB LED model 514C:8850).</p>
<p>Copyright © {COPYRIGHT_EN}</p>
<p>This program is <b>free software</b>: you can redistribute it and/or modify it under the terms of the
<a href="{GPL_URL}">GNU General Public License</a> as published by the Free Software Foundation, either
version 3 of the License, or (at your option) any later version.</p>
<p>This program is distributed in the hope that it will be useful, but <b>WITHOUT ANY WARRANTY</b>; without
even the implied warranty of MERCHANTABILITY or FITNESS FOR A PARTICULAR PURPOSE. See the license for more
details (“View license” button).</p>
<p><b>Source code</b>: provided with the program ({SOURCE_ZIP}).</p>
<h3>Acknowledgements</h3>
<p>The keyboard programming format was established from the
<a href="{REFERENCE_URL}">ch57x-keyboard-tool</a> project by Mikhail Trishchenkov (kriomant), MIT license,
then verified and extended on the hardware. See “Third-party notices”.</p>
<p><i>MiniKeyMapper is an independent project, not affiliated with the mini keyboard manufacturer or with the
publisher of the software supplied with it.</i></p>
<h3>Third-party components</h3>
<table cellpadding="3"><tr><th align="left">Component</th><th align="left">License</th>
<th align="left">Author</th></tr>{rows}</table>"""
    return f"""<html><body style="font-family:'Segoe UI'; font-size:10pt;">
<h2 style="color:#1f4f80;">{APP_NAME} {APP_VERSION}</h2>{body}</body></html>"""


def license_path(base_path, name='LICENSE'):
    return os.path.join(base_path, name)


class LicenseDialog(QDialog):
    """Affiche un fichier texte livré avec le programme (licence, avis tiers)."""

    def __init__(self, base_path, parent=None, name='LICENSE', title=None):
        super().__init__(parent)
        self.setWindowTitle(title or tr("Licence publique générale GNU v3"))
        self.resize(700, 640)
        text = QPlainTextEdit(); text.setReadOnly(True)
        text.setFont(QFont('Consolas', 9))
        try:
            with open(license_path(base_path, name), encoding='utf-8') as f:
                text.setPlainText(f.read())
        except OSError:
            text.setPlainText(GPL_URL if name == 'LICENSE' else REFERENCE_URL)
        bb = QDialogButtonBox(QDialogButtonBox.StandardButton.Close)
        bb.rejected.connect(self.reject)
        lay = QVBoxLayout(self); lay.addWidget(text); lay.addWidget(bb)


class AboutDialog(QDialog):
    def __init__(self, base_path, icon_path, parent=None):
        super().__init__(parent)
        self.base_path = base_path
        self.setWindowTitle(tr("À propos de MiniKeyMapper"))
        self.resize(560, 600)
        if os.path.exists(icon_path):
            self.setWindowIcon(QIcon(icon_path))
        head = QHBoxLayout()
        if os.path.exists(icon_path):
            logo = QLabel(); logo.setPixmap(QIcon(icon_path).pixmap(64, 64))
            head.addWidget(logo, 0, Qt.AlignmentFlag.AlignTop)
        browser = QTextBrowser(); browser.setOpenExternalLinks(True)
        browser.setHtml(about_html(base_path))
        head.addWidget(browser, 1)
        bb = QDialogButtonBox(QDialogButtonBox.StandardButton.Close)
        lic = QPushButton(tr("Voir la licence"))
        lic.clicked.connect(lambda: LicenseDialog(self.base_path, self).exec())
        bb.addButton(lic, QDialogButtonBox.ButtonRole.ActionRole)
        notices = QPushButton(tr("Avis tiers"))
        notices.clicked.connect(lambda: LicenseDialog(self.base_path, self, 'THIRD-PARTY-NOTICES.txt',
                                                      tr("Avis concernant les composants tiers")).exec())
        bb.addButton(notices, QDialogButtonBox.ButtonRole.ActionRole)
        bb.rejected.connect(self.reject)
        lay = QVBoxLayout(self); lay.addLayout(head); lay.addWidget(bb)
