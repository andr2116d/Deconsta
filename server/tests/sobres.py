"""El lado del navegador de los sobres, para las pruebas: lo que hace el client con WebCrypto."""

import base64
import json
import os
import time
from typing import Any

from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from cryptography.hazmat.primitives.kdf.hkdf import HKDF
from cryptography.hazmat.primitives.serialization import Encoding, PublicFormat
from fastapi.testclient import TestClient

from app.core.sobre import INFO_IDA, INFO_VUELTA, SAL


def _b64(datos: bytes) -> str:
    return base64.urlsafe_b64encode(datos).rstrip(b"=").decode()


def _de_b64(texto: str) -> bytes:
    return base64.urlsafe_b64decode(texto + "=" * (-len(texto) % 4))


class Navegador:
    """Un par efímero, como el que genera el client para cada operación."""

    def __init__(self, cliente: TestClient) -> None:
        respuesta = cliente.get("/api/v1/seguridad/clave-sobre")
        self._servidor = ec.EllipticCurvePublicKey.from_encoded_point(
            ec.SECP256R1(), _de_b64(respuesta.json()["clave_publica"])
        )
        self._privada = ec.generate_private_key(ec.SECP256R1())
        self.clave = _b64(
            self._privada.public_key().public_bytes(Encoding.X962, PublicFormat.UncompressedPoint)
        )

    def _clave(self, info: bytes) -> bytes:
        secreto = self._privada.exchange(ec.ECDH(), self._servidor)
        return HKDF(algorithm=hashes.SHA256(), length=32, salt=SAL, info=info).derive(secreto)

    def sobre(
        self,
        contenido: dict[str, Any],
        proposito: str,
        cuenta: object,
        emitido: float | None = None,
    ) -> dict[str, str]:
        nonce = os.urandom(12)
        claro = json.dumps(
            {**contenido, "emitido_en": emitido if emitido is not None else time.time() * 1000}
        ).encode()
        cifrado = AESGCM(self._clave(INFO_IDA)).encrypt(
            nonce, claro, f"{proposito}|{cuenta}".encode()
        )
        return {"clave": self.clave, "nonce": _b64(nonce), "datos": _b64(cifrado)}

    def abrir(self, sellado: dict[str, str], proposito: str, cuenta: object) -> Any:
        claro = AESGCM(self._clave(INFO_VUELTA)).decrypt(
            _de_b64(sellado["nonce"]), _de_b64(sellado["datos"]), f"{proposito}|{cuenta}".encode()
        )
        return json.loads(claro)

    @property
    def encabezados(self) -> dict[str, str]:
        return {"X-Clave-Sobre": self.clave}
