"""Cria e assina o manifesto de uma versão: python tools/assinar_manifesto.py <versão> <pasta dist>  (chave privada em UPDATE_PRIVATE_KEY)."""
import base64
import hashlib
import json
import os
import sys
from pathlib import Path

from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

version, folder = sys.argv[1].lstrip('v'), Path(sys.argv[2])
assets = {}
for item in sorted(folder.glob('*-Setup.exe')):
    assets[item.name] = {'sha256': hashlib.sha256(item.read_bytes()).hexdigest(), 'size': item.stat().st_size}
if not assets:
    raise SystemExit('Nenhum *-Setup.exe em ' + str(folder))
manifest = json.dumps({'version': version, 'assets': assets}, indent=2, sort_keys=True).encode('utf-8')
key = Ed25519PrivateKey.from_private_bytes(base64.b64decode(os.environ['UPDATE_PRIVATE_KEY'].strip()))
for name, data in assets.items():
    (folder / (name + '.sha256')).write_text(data['sha256'] + '  ' + name + '\n', encoding='ascii')       # igual ao do ZIP: «hash  arquivo»
(folder / 'manifest.json').write_bytes(manifest)
(folder / 'manifest.json.sig').write_bytes(base64.b64encode(key.sign(manifest)))
print('Manifesto assinado:', ', '.join(assets))
