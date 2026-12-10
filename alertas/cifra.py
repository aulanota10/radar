"""Cifra da fila do envio diário: só o servidor da área do aluno lê.

O servidor gera o par de chaves X25519 (servidor/chave-fila.sh, no repositório da área) e guarda a privada em
/srv/alertas/segredos.env; só a pública vem para cá, em alertas/envio/chave-servidor.txt. Nenhum segredo fica no
GitHub. Cada fila leva uma chave efêmera: X25519 com a chave do servidor, HKDF-SHA256 e ChaCha20-Poly1305 sobre o
JSON compactado com gzip. O mesmo código está em area/cifra.py no repositório da área; se um mudar, o outro muda
junto (os testes dos dois conferem o mesmo vetor).
"""
import base64, gzip, json

from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric.x25519 import X25519PrivateKey, X25519PublicKey
from cryptography.hazmat.primitives.ciphers.aead import ChaCha20Poly1305
from cryptography.hazmat.primitives.kdf.hkdf import HKDF

ALG = "X25519-HKDF-SHA256-ChaCha20Poly1305"
INFO = b"aulanota10 fila v1"
RAW = (serialization.Encoding.Raw, serialization.PublicFormat.Raw)


def _b64e(b):
    return base64.urlsafe_b64encode(b).decode().rstrip("=")


def _b64d(t):
    t = t.strip()
    return base64.urlsafe_b64decode(t + "=" * (-len(t) % 4))


def _chave(segredo, epk, pub):
    return HKDF(algorithm=hashes.SHA256(), length=32, salt=epk + pub, info=INFO).derive(segredo)


def cifrar(dados, chave_publica, _efemera=None):
    pub = _b64d(chave_publica)
    if len(pub) != 32:
        raise ValueError("chave pública do servidor inválida")
    eph = _efemera or X25519PrivateKey.generate()
    epk = eph.public_key().public_bytes(*RAW)
    k = _chave(eph.exchange(X25519PublicKey.from_public_bytes(pub)), epk, pub)
    ct = ChaCha20Poly1305(k).encrypt(b"\0" * 12, gzip.compress(dados, mtime=0), INFO)
    return {"v": 1, "alg": ALG, "para": _b64e(pub), "epk": _b64e(epk), "ct": _b64e(ct)}


def decifrar(envelope, chave_privada):
    if envelope.get("v") != 1 or envelope.get("alg") != ALG:
        raise ValueError("formato de fila desconhecido")
    priv = X25519PrivateKey.from_private_bytes(_b64d(chave_privada))
    pub = priv.public_key().public_bytes(*RAW)
    if envelope.get("para") != _b64e(pub):
        raise ValueError("a fila foi cifrada para outra chave do servidor")
    epk = _b64d(envelope["epk"])
    k = _chave(priv.exchange(X25519PublicKey.from_public_bytes(epk)), epk, pub)
    return gzip.decompress(ChaCha20Poly1305(k).decrypt(b"\0" * 12, _b64d(envelope["ct"]), INFO))


def chave_publica(chave_privada):
    return _b64e(X25519PrivateKey.from_private_bytes(_b64d(chave_privada)).public_key().public_bytes(*RAW))

