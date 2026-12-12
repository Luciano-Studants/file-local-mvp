"""Gera o par de chaves Ed25519 das atualizações. Rode UMA vez, no seu computador.

  python tools/gerar_chave_assinatura.py

- A linha «UPDATE_PUBLIC_KEY» vai em updater.py (é pública, pode ir para o Git).
- A chave PRIVADA vai só para o GitHub: Settings → Secrets and variables → Actions → New repository secret, nome UPDATE_PRIVATE_KEY.
  Nunca a coloque no Git, em chat ou em e-mail. Se vazar, gere outro par e publique uma versão nova com a chave pública nova.
"""
import base64

from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

key = Ed25519PrivateKey.generate()
private = key.private_bytes(serialization.Encoding.Raw, serialization.PrivateFormat.Raw, serialization.NoEncryption())
public = key.public_key().public_bytes(serialization.Encoding.Raw, serialization.PublicFormat.Raw)
print('Chave PÚBLICA (cole em updater.py):')
print(f"UPDATE_PUBLIC_KEY = '{base64.b64encode(public).decode()}'")
print('\nChave PRIVADA (cole no segredo UPDATE_PRIVATE_KEY do GitHub; não guarde em outro lugar):')
print(base64.b64encode(private).decode())
