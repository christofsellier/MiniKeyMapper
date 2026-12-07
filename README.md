# MiniKeyMapper v2

Logiciel de configuration pour mini-clavier CH57x (12 touches + 2 molettes,
USB `1189:8842`, et modèle récent à LED RGB `514C:8850`). Remplace le logiciel chinois d'origine.

## Utilisation

Lancer `dist\MiniKeyMapper.exe` (ou `python MiniKeyMapper.pyw`).

Interface en français ou en anglais (🌐 en bas à droite ; « Auto » suit la langue de Windows).
Mode d'emploi complet intégré : bouton **❓ Aide** ou touche **F1** (dans la fenêtre d'une touche,
F1 ouvre directement la section utile).

1. Choisir la couche (onglets Couche 1/2/3 — le bouton latéral du clavier change de couche).
2. Cliquer sur une touche ou une action de molette (⟲ gauche, ● appui, ⟳ droite).
   Glisser une touche sur une autre échange leurs configurations ; **Ctrl + glisser**
   copie. Survoler un onglet de couche pendant le glisser permet de déposer sur une autre couche.
3. Choisir le mode :
   - **Dans le clavier** (vert) : raccourci/séquence (18 accords max), texte court,
     multimédia, souris. Stocké dans le clavier, marche sur n'importe quel PC sans l'appli.
   - **Par l'appli PC** (bleu) : texte de toute longueur, raccourci, lancer un programme,
     ouvrir une URL. Le clavier envoie une touche F13–F24 que l'appli intercepte :
     l'appli doit tourner (icône dans la barre des tâches).
     Le texte est collé via le presse-papiers (son texte précédent est restauré ; un
     contenu non textuel, comme une image, est perdu). Option « Frapper » pour les applis
     qui refusent Ctrl+V.
   Pour un raccourci, le bouton **⏺ Enregistrer** capture la combinaison avant Windows
   et les autres applis (Ctrl+W de Greenshot, Ctrl+Win…) sans la déclencher, y compris
   une combinaison de modificateurs seuls. Seul Ctrl+Alt+Suppr est impossible à capturer : l'écrire à la main
   (`ctrl+alt+del`) en mode clavier, où il fonctionne.
   Pour lancer une appli, préférer le bouton **Applications…** (liste du menu Démarrer) :
   les applis du Store (Teams…) sont alors lancées par leur identifiant stable
   `shell:AppsFolder\…`, qui ne change pas à chaque mise à jour, contrairement à leur
   chemin dans `WindowsApps`.
4. **LED** (au-dessus des touches) : un réglage par couche pour tout le clavier — éteintes,
   rétroéclairage fixe (8 couleurs), allumage de la touche pressée, effets « choc »
   (7 couleurs). « Essayer » l'applique tout de suite ; « Inchangé » ne touche à rien.
   Le protocole connu ne permet pas une couleur différente par touche.
5. **Envoyer au clavier**. Les emplacements « non configurés » ne sont pas modifiés.

Fermer la fenêtre la réduit dans la barre des tâches ; le menu de l'icône permet de
désactiver les actions PC, de lancer l'appli au démarrage de Windows, ou de quitter.

La configuration est dans `%APPDATA%\MiniKeyMapper\profil.json` (menu de l'icône →
« Ouvrir le dossier de configuration »). Mode portable : si un `profil.json` existe à côté
de l'exe, c'est lui qui est utilisé. Au premier lancement, un ancien `config.json` (format v1)
placé à côté de l'exe est importé dans la couche 1.

## Disposition clavier

Le clavier envoie des *positions* de touches (QWERTY US). L'appli traduit les caractères
selon la disposition Windows active au moment de l'envoi : en AZERTY, `ctrl+a` est bien
programmé comme Ctrl+A. Si tu changes de disposition, renvoie la configuration.
Forme brute possible : `<0x04>` = code d'usage HID.

## Structure

| Fichier | Rôle |
|---|---|
| `minikey/device.py` | Protocole HID de programmation (interface 0, report ID 3, trames 64 octets) |
| `minikey/layout.py` | Caractère → position HID selon la disposition Windows |
| `minikey/config.py` | Profil, import v1, attribution des déclencheurs F13–F24 |
| `minikey/listener.py` | Hook clavier global, exécution des actions PC |
| `minikey/app.py` | Interface PyQt6 + icône de barre des tâches |
| `minikey/i18n.py`, `i18n_en.py` | Traductions (français = source, dictionnaire anglais) |
| `minikey/help/` | Mode d'emploi HTML (FR et EN) |

Construction de l'exe et du paquet de distribution : double-cliquer `build_exe.bat`
(installe les dépendances, lance `python -m PyInstaller --noconfirm MiniKeyMapper.spec`, puis crée
`release\MiniKeyMapper-<version>.zip` avec l'exe, le lisez-moi, la licence et le code source).

## Protocole (résumé)

Affectation : `03 fe <id> <couche+1> <type> 00 00 00 00 00 <données…>` puis
`03 aa aa`, `03 fd fe ff`, `03 aa aa`.

- id : touches 1–12, molette 1 = 16/17/18 (gauche/appui/droite), molette 2 = 19/20/21
- LED : `03 fe b0 <couche+1> 08 00 00 00 00 00 01 00 <(couleur<<4)|mode>` puis `03 fd fe ff` ;
  modes 1 fixe, 2 choc, 3 choc2, 4 appui ; 0x05 et 0x00 = blanc fixe, 0x10 = éteint (vérifié) ;
  couleurs 1 rouge…7 violet
- type 1 clavier : `<nb accords> (<modifs> <code>)…` ; type 2 multimédia : `00 <code LE 16 bits>` ;
  type 3 souris ; type 5 délai (`<ms LE>`)
- Le clavier ne peut pas relire sa configuration.

### Modèle récent `514C:8850` (LED RGB)

Identification : `03 fb fb fb` → réponse `03 fb <type> <sous-type> <version>` (ici `0c 02 0b`).
Une version > 9 utilise ce format (retrouvé dans `MINI_KEYBOARD.exe`, vérifié sur le matériel) :

- Affectation : `03 fd <id> <couche+1> <type> 01 <nb> 00 00` puis `nb` entrées de 3 octets
  `<code> 00 00` ; les modificateurs sont des entrées à part (`f1` Ctrl, `f2` Shift, `f3` Alt,
  `f4` Win, `f5`–`f8` à droite) placées avant la touche. id : comme l'ancien modèle (touches 1–12,
  molette 1 = 16–18, molette 2 = 19–21) ; 24 emplacements, 13–15 et 22–24 sans commande physique.
  Une seule trame de fin `03 fd fe ff` après tout l'envoi.
- LED : `03 fe b0 <couche 0–2> <mode> <16 × R G B>` (position n = touche n). Modes : 0 éteint,
  1 fixe, 2 flash à l'appui, 3 onde à l'appui, 4 chenillard RGB, 5 vague par colonne,
  6 couleurs par rangée.
- Relecture : `03 fa <nb> 00 <couche>` (touches), `03 fa b0 <couche>` (LED).
- Multimédia : `03 fd <id> <couche+1> 02 01 02 00 00 <code LE 16 bits>` (relevé sur une config
  écrite par le logiciel d'origine ; codes < 0x100 seulement pour l'instant).
- Souris : `03 fd <id> <couche+1> 03 01 04 00 00 <modif> 00 00 <boutons> 00 00 <X> 00 00 <Y> 00 00 <molette>`
  (boutons 01 gauche, 02 droit, 04 milieu ; molette 01 haut, ff bas ; modif f1 Ctrl… ; relevé).
  Zoom avant / arrière = Ctrl (f1) + molette.
- Pas encore pris en charge sur ce modèle : délais stockés dans le clavier.
- Diagnostic : voir les options en tête de `tools/diag_hid.py`.

Configuration d'usine (couche 1) : touches = a…l, molette 1 = volume −/muet/+,
molette 2 = 4/5/6. Bouton « Restaurer usine ».

Format de programmation établi d'après [ch57x-keyboard-tool](https://github.com/kriomant/ch57x-keyboard-tool)
de Mikhail Trishchenkov (kriomant, licence MIT), puis vérifié et complété sur le matériel
(par exemple : sur ce clavier, l'extinction des LED est `0x10` et non `0x00`).
Voir [THIRD-PARTY-NOTICES.txt](THIRD-PARTY-NOTICES.txt).

MiniKeyMapper est un projet indépendant, sans lien avec le fabricant du clavier ni avec l'éditeur
du logiciel fourni avec celui-ci (`MINI_KEYBOARD.exe`), dont il ne contient aucun fichier.

## Licence

MiniKeyMapper — Copyright © 2025-2026 les contributeurs de MiniKeyMapper.

Ce programme est un logiciel libre, distribué sous la **Licence publique générale GNU,
version 3 ou (à votre choix) toute version ultérieure** (GPL-3.0-or-later). Texte complet :
[LICENSE](LICENSE). Il est fourni SANS AUCUNE GARANTIE.

Toute distribution de l'exe doit être accompagnée du code source (ou d'une offre écrite de le
fournir) : le paquet de distribution inclut `MiniKeyMapper-<version>-source.zip`.

Composants tiers inclus dans l'exe : Python (PSF License), Qt 6 (LGPL v3), PyQt6 (GPL v3),
keyboard (MIT), hidapi (BSD / GPL v3), chargeur PyInstaller (GPL v2+ avec exception).
Le détail figure dans la fenêtre « À propos » de l'application.
