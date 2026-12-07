# MiniKeyMapper — Copyright (C) 2025-2026 les contributeurs de MiniKeyMapper
# SPDX-License-Identifier: GPL-3.0-or-later
"""Diagnostic : liste les interfaces HID des mini-claviers connus ou suspects.

    python tools/diag_hid.py          -> liste seulement (rien n'est envoyé)
    python tools/diag_hid.py --info   -> demande au clavier son type (lecture seule)
    python tools/diag_hid.py --read [n] -> relit n emplacements de la couche 1 (18 par défaut)
    python tools/diag_hid.py --test   -> touche 1 couche 1 = « b » (--test a : remet « a »)
    python tools/diag_hid.py --ledread          -> relit les LED des 3 couches (lecture seule)
    python tools/diag_hid.py --led2 1 ff0000    -> LED couche 1, mode 1, rouge (modèles récents)
    python tools/diag_hid.py --ledmap           -> positions 1/2/3/12 en rouge/vert/bleu/blanc
    python tools/diag_hid.py --led             -> ANCIEN modèle 1189:8842 seulement : LED rouge, couche 1

Nécessite : pip install hidapi
"""
import sys

import hid

CANDIDATS = {0x1189, 0x514C}

devs = [d for d in hid.enumerate() if d['vendor_id'] in CANDIDATS]
if not devs:
    print("Aucun périphérique VID 1189 / 514C trouvé.")
    sys.exit(1)

for d in devs:
    print(f"{d['vendor_id']:04X}:{d['product_id']:04X}  interface={d['interface_number']}  "
          f"usage_page=0x{d['usage_page']:04X}  usage=0x{d['usage']:04X}  "
          f"{d['manufacturer_string']!r} {d['product_string']!r}")

if '--info' in sys.argv:
    # Requête d'identification du logiciel d'origine : 03 fb fb fb, réponse 64 octets.
    # Octets 1, 2, 3 de la réponse = type, sous-type, version du clavier.
    cibles = [d for d in devs if d['usage_page'] == 0xFF00]
    if not cibles:
        print("\nAucune interface 0xFF00 trouvée.")
        sys.exit(1)
    d = cibles[0]
    dev = hid.device()
    dev.open_path(d['path'])
    dev.write(bytes([0x03, 0xfb, 0xfb, 0xfb]) + bytes(61))
    rep = dev.read(64, 1000)
    dev.close()
    print(f"\nRéponse de {d['vendor_id']:04X}:{d['product_id']:04X} ({len(rep)} octets) :")
    print(' '.join(f'{b:02x}' for b in rep) or '(aucune réponse)')

if '--read' in sys.argv:
    # Relecture de la configuration (modèles récents, version > 9), comme le logiciel
    # d'origine : 03 fa <nb touches> 00 <couche>, puis une réponse de 64 octets par touche.
    cibles = [d for d in devs if d['usage_page'] == 0xFF00]
    d = cibles[0]
    dev = hid.device()
    dev.open_path(d['path'])
    i = sys.argv.index('--read')
    nb = int(sys.argv[i + 1]) if len(sys.argv) > i + 1 and sys.argv[i + 1].isdigit() else 18
    print(f"\nLecture de la couche 1 ({nb} emplacements demandés) :")
    dev.write(bytes([0x03, 0xfa, nb, 0x00, 0x01]) + bytes(60))
    for i in range(nb):
        rep = dev.read(64, 1000)
        if not rep:
            print(f"  (plus de réponse après {i})")
            break
        print(' '.join(f'{b:02x}' for b in rep[:32]))
    dev.close()

if '--test' in sys.argv:
    # Programme la touche 1, couche 1 = « b » (code HID 0x05) au format v>9 :
    # 03 fd <touche> <couche> <type 1=clavier> 01 <nb> 00 00 <code> …, puis 03 fd fe ff.
    # « --test a » remet la touche 1 sur « a » (valeur d'usine).
    code = 0x04 if sys.argv[-1] == 'a' else 0x05
    cibles = [d for d in devs if d['usage_page'] == 0xFF00]
    d = cibles[0]
    dev = hid.device()
    dev.open_path(d['path'])
    for frame in ([0x03, 0xfd, 0x01, 0x01, 0x01, 0x01, 0x01, 0x00, 0x00, code],
                  [0x03, 0xfd, 0xfe, 0xff]):
        n = dev.write(bytes(frame) + bytes(65 - len(frame)))
        print(f"  écrit {n} octets")
    dev.close()
    print(f"\nTouche 1, couche 1 programmée sur « {'a' if code == 4 else 'b'} ». Appuie dessus pour vérifier.")

if '--ledread' in sys.argv:
    # Relecture des LED (modèles récents) : 03 fa b0 <couche 0-2>, réponse de 64 octets.
    d = [x for x in devs if x['usage_page'] == 0xFF00][0]
    dev = hid.device()
    dev.open_path(d['path'])
    for layer in range(3):
        dev.write(bytes([0x03, 0xfa, 0xb0, layer]) + bytes(61))
        rep = dev.read(64, 1000)
        print(f"\nLED couche {layer + 1} :")
        print(' '.join(f'{b:02x}' for b in rep) or '(aucune réponse)')
    dev.close()

if '--led2' in sys.argv:
    # LED (modèles récents), couche 1 : 03 fe b0 00 <mode> puis 16 couleurs R G B.
    # Usage : --led2 <mode 0-5> <RRGGBB>   ex. --led2 1 ff0000
    i = sys.argv.index('--led2')
    mode = int(sys.argv[i + 1])
    rgb = bytes.fromhex(sys.argv[i + 2])
    d = [x for x in devs if x['usage_page'] == 0xFF00][0]
    dev = hid.device()
    dev.open_path(d['path'])
    frame = bytes([0x03, 0xfe, 0xb0, 0x00, mode]) + rgb * 16
    n = dev.write(frame + bytes(65 - len(frame)))
    dev.close()
    print(f"\nEnvoyé ({n} octets) : couche 1, mode {mode}, couleur {rgb.hex()} sur les 16 positions.")

if '--ledmap' in sys.argv:
    # Couche 1, mode fixe : position 1 rouge, 2 vert, 3 bleu, 12 blanc, le reste éteint.
    cols = [b'\x00\x00\x00'] * 16
    cols[0], cols[1], cols[2], cols[11] = b'\xff\x00\x00', b'\x00\xff\x00', b'\x00\x00\xff', b'\xff\xff\xff'
    d = [x for x in devs if x['usage_page'] == 0xFF00][0]
    dev = hid.device()
    dev.open_path(d['path'])
    frame = bytes([0x03, 0xfe, 0xb0, 0x00, 0x01]) + b''.join(cols)
    dev.write(frame + bytes(65 - len(frame)))
    dev.close()
    print("\nEnvoyé : position 1 rouge, 2 vert, 3 bleu, 12 blanc, le reste éteint.")

if '--led' in sys.argv:
    cibles = [d for d in devs if d['usage_page'] == 0xFF00]
    if not cibles:
        print("\nAucune interface 0xFF00 : test LED impossible, envoie-moi la liste ci-dessus.")
        sys.exit(1)
    d = cibles[0]
    print(f"\nTest LED sur {d['vendor_id']:04X}:{d['product_id']:04X} (couche 1, rouge fixe)...")
    dev = hid.device()
    dev.open_path(d['path'])
    code = (1 << 4) | 1  # couleur 1 = rouge, mode 1 = fixe
    for frame in ([0x03, 0xfe, 0xb0, 0x01, 0x08, 0, 0, 0, 0, 0, 0x01, 0, code],
                  [0x03, 0xfd, 0xfe, 0xff]):
        n = dev.write(bytes(frame) + bytes(65 - len(frame)))
        print(f"  écrit {n} octets")
    dev.close()
    print("Le rétroéclairage de la couche 1 doit être rouge fixe.")
