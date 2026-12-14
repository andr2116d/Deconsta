"""Sobres cifrados: los datos más sensibles (la tarjeta del gerente, las cuentas y billeteras de
sus proveedores) viajan cifrados dentro del cuerpo de la solicitud y de la respuesta, además de
HTTPS. Así no se leen en registros, proxys ni herramientas del navegador que guarden el tráfico.

El servidor tiene un par ECDH P-256 estable, derivado de CLAVE_CIFRADO_DATOS (no hace falta otra
variable). El navegador genera un par efímero por sobre: con su clave privada y la pública del
servidor, los dos llegan al mismo secreto, y de él HKDF-SHA256 saca la clave AES-256-GCM.

- Ida: `{clave, nonce, datos}`. `clave` es la pública efímera del navegador. El dato asociado ata
  el sobre a su propósito y a la cuenta, y el contenido lleva `emitido_en`: un sobre de otra cuenta,
  de otro propósito o de hace más de SOBRE_VIGENCIA no se abre.
- Vuelta: el navegador manda su pública efímera en el encabezado X-Clave-Sobre y el servidor cifra
  la respuesta para ella: `{nonce, datos}`. Solo ese navegador la descifra.
"""

import base64
import hashlib
import json
import os
import time
from dataclasses import dataclass
from typing import Any

from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from cryptography.hazmat.primitives.kdf.hkdf import HKDF
from cryptography.hazmat.primitives.serialization import Encoding, PublicFormat

SAL = b"deconsta-sobre"
INFO_IDA = b"deconsta-sobre-ida-v1"
INFO_VUELTA = b"deconsta-sobre-vuelta-v1"
LONGITUD_NONCE = 12
# Cuánto vale un sobre: de sobra para enviar un formulario, poco para reenviarlo después.
SOBRE_VIGENCIA_SEGUNDOS = 300


class SobreInvalido(Exception):
    """El sobre no se pudo abrir: está alterado, es de otra cuenta o propósito, o venció."""


def _b64(datos: bytes) -> str:
    return base64.urlsafe_b64encode(datos).rstrip(b"=").decode()


def _desde_b64(texto: str) -> bytes:
    try:
        return base64.urlsafe_b64decode(texto + "=" * (-len(texto) % 4))
    except (ValueError, TypeError) as error:
        raise SobreInvalido() from error


@dataclass(frozen=True)
class Sobre:
    clave: str
    nonce: str
    datos: str


@dataclass(frozen=True)
class SobreRespuesta:
    nonce: str
    datos: str


class Sobres:
    def __init__(self, clave_cifrado: bytes) -> None:
        # Un escalar estable para P-256, derivado de la clave de cifrado y separado de su uso.
        semilla = hashlib.sha256(b"deconsta-transporte|" + clave_cifrado).digest()
        orden = 0xFFFFFFFF00000000FFFFFFFFFFFFFFFFBCE6FAADA7179E84F3B9CAC2FC632551
        escalar = int.from_bytes(semilla, "big") % (orden - 1) + 1
        self._privada = ec.derive_private_key(escalar, ec.SECP256R1())
        self._publica = self._privada.public_key().public_bytes(
            Encoding.X962, PublicFormat.UncompressedPoint
        )

    @property
    def clave_publica(self) -> str:
        return _b64(self._publica)

    def _clave(self, publica_ajena: str, info: bytes) -> bytes:
        try:
            ajena = ec.EllipticCurvePublicKey.from_encoded_point(
                ec.SECP256R1(), _desde_b64(publica_ajena)
            )
        except ValueError as error:
            raise SobreInvalido() from error
        secreto = self._privada.exchange(ec.ECDH(), ajena)
        return HKDF(algorithm=hashes.SHA256(), length=32, salt=SAL, info=info).derive(secreto)

    def abrir(self, sobre: Sobre, proposito: str, cuenta: str) -> dict[str, Any]:
        """El contenido del sobre, si es de esta cuenta y este propósito y no venció."""
        clave = self._clave(sobre.clave, INFO_IDA)
        try:
            claro = AESGCM(clave).decrypt(
                _desde_b64(sobre.nonce), _desde_b64(sobre.datos), f"{proposito}|{cuenta}".encode()
            )
            contenido = json.loads(claro)
        except (InvalidTag, ValueError) as error:
            raise SobreInvalido() from error
        emitido = contenido.pop("emitido_en", None) if isinstance(contenido, dict) else None
        if not isinstance(emitido, int | float) or abs(time.time() * 1000 - emitido) > (
            SOBRE_VIGENCIA_SEGUNDOS * 1000
        ):
            raise SobreInvalido()
        return contenido

    def sellar(
        self, contenido: object, publica_cliente: str, proposito: str, cuenta: str
    ) -> SobreRespuesta:
        """Cifra la respuesta para la clave efímera del navegador que la pidió."""
        clave = self._clave(publica_cliente, INFO_VUELTA)
        nonce = os.urandom(LONGITUD_NONCE)
        cifrado = AESGCM(clave).encrypt(
            nonce,
            json.dumps(contenido, ensure_ascii=False, default=str).encode(),
            f"{proposito}|{cuenta}".encode(),
        )
        return SobreRespuesta(_b64(nonce), _b64(cifrado))
