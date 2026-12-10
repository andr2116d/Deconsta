"""Avisos en el dispositivo con Web Push (RFC 8030) y claves VAPID (RFC 8292).

La clave privada VAPID se configura en VAPID_CLAVE_PRIVADA como los 32 bytes de la clave P-256 en
base64url, o como su DER (PKCS #8) en base64, que es lo que genera Terraform; la pública se deriva
de ella. Sin clave, los avisos en el dispositivo quedan apagados y
las notificaciones siguen llegando a la campana. Para generar un par:

    uv run python -m app.notificaciones.infraestructura.push
"""

import base64
import json
import logging
import sys

from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.hazmat.primitives.serialization import Encoding, PublicFormat
from py_vapid import Vapid
from pywebpush import WebPushException, webpush

from app.notificaciones.dominio.modelos import Suscripcion
from app.notificaciones.dominio.puertos import MensajePush

logger = logging.getLogger(__name__)

# Un aviso de «vence hoy» deja de servir al terminar el día.
VIGENCIA_SEGUNDOS = 12 * 3600
TIEMPO_ESPERA_SEGUNDOS = 10
# El servicio de avisos dice así que la suscripción ya no existe.
SUSCRIPCION_VENCIDA = {404, 410}
LARGO_CLAVE_CRUDA = 32


def _b64url(datos: bytes) -> str:
    return base64.urlsafe_b64encode(datos).rstrip(b"=").decode()


def _desde_b64url(texto: str) -> bytes:
    """Acepta los dos alfabetos: base64url y el base64 estándar del DER."""
    limpio = texto.replace("+", "-").replace("/", "_").rstrip("=")
    return base64.urlsafe_b64decode(limpio + "=" * (-len(limpio) % 4))


class EnviadorWebPush:
    def __init__(self, clave_privada: str | None, contacto: str) -> None:
        self._vapid: Vapid | None = None
        self._clave_publica: str | None = None
        self._contacto = contacto
        if clave_privada:
            clave = clave_privada.strip()
            # py_vapid recibe la clave aún en base64: 32 bytes son la clave en crudo; más, su DER.
            crudo = len(_desde_b64url(clave)) == LARGO_CLAVE_CRUDA
            self._vapid = (Vapid.from_raw if crudo else Vapid.from_der)(clave.encode())
            self._clave_publica = _b64url(
                self._vapid.public_key.public_bytes(Encoding.X962, PublicFormat.UncompressedPoint)
            )

    @property
    def clave_publica(self) -> str | None:
        return self._clave_publica

    def enviar(self, suscripcion: Suscripcion, mensaje: MensajePush) -> bool:
        if self._vapid is None:
            return True
        datos = json.dumps(
            {
                "titulo": mensaje.titulo,
                "cuerpo": mensaje.cuerpo,
                "url": mensaje.url,
                "etiqueta": mensaje.etiqueta,
            },
            ensure_ascii=False,
        )
        try:
            webpush(
                {
                    "endpoint": suscripcion.endpoint,
                    "keys": {"p256dh": suscripcion.p256dh, "auth": suscripcion.auth},
                },
                datos,
                vapid_private_key=self._vapid,
                vapid_claims={"sub": self._contacto},
                ttl=VIGENCIA_SEGUNDOS,
                timeout=TIEMPO_ESPERA_SEGUNDOS,
                headers={"Urgency": "high"},
            )
        except WebPushException as error:
            estado = error.response.status_code if error.response is not None else None
            if estado in SUSCRIPCION_VENCIDA:
                return False
            logger.warning("El servicio de avisos respondió %s", estado)
        except Exception:
            # La notificación ya está guardada: la verá en la campana al abrir la aplicación.
            logger.warning("No se pudo entregar un aviso en el dispositivo", exc_info=True)
        return True


def generar_claves() -> tuple[str, str]:
    """Un par VAPID nuevo: (privada, pública), ambas en base64url."""
    privada = ec.generate_private_key(ec.SECP256R1())
    crudo = privada.private_numbers().private_value.to_bytes(32, "big")
    publica = privada.public_key().public_bytes(Encoding.X962, PublicFormat.UncompressedPoint)
    return _b64url(crudo), _b64url(publica)


if __name__ == "__main__":
    clave_privada, clave_publica = generar_claves()
    sys.stdout.write(f"VAPID_CLAVE_PRIVADA={clave_privada}\n# Clave pública: {clave_publica}\n")
