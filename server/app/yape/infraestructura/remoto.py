"""El celular de pagos visto desde la API: lo maneja el servicio de pagos de la Mac (`servicio.py`),
al que se llega por Tailscale con un token. Cumple los mismos puertos que el celular local
(Yape, Plin, BCP, la verificación en Sip y la de la tarjeta), así que los casos de uso no cambian.

Cada operación lleva un id que pone la API: si un corte de red obliga a repetir el pedido, el
servicio devuelve la misma operación y el pago no se hace dos veces. Luego se consulta cada
segundo por dónde va. Si el servicio deja de responder a mitad de un pago, el envío queda en duda:
el celular pudo terminarlo.
"""

import json
import logging
import time
import urllib.error
import urllib.request
from collections.abc import Callable
from decimal import Decimal
from typing import Any
from uuid import uuid4

from app.proveedores.dominio.modelos import TarjetaVerificada
from app.yape.dominio.errores import FalloCelular
from app.yape.dominio.modelos import Constancia, Paso, TitularBilletera
from app.yape.infraestructura.servicio import (
    constancia_de_dict,
    tarjeta_de_dict,
    titular_de_dict,
)

logger = logging.getLogger(__name__)

# (método, url, token, cuerpo, segundos) → (estado HTTP, cuerpo JSON). Lanza OSError si no llega.
Pedido = Callable[[str, str, str, dict[str, Any] | None, float], tuple[int, dict[str, Any]]]

# Lo más que tarda una operación: la app del banco y la constancia (unos minutos en el peor caso).
LIMITE_OPERACION = 360.0
# Consultas seguidas sin respuesta antes de rendirse.
FALLAS_SEGUIDAS = 20


def pedir_http(
    metodo: str, url: str, token: str, cuerpo: dict[str, Any] | None, espera: float
) -> tuple[int, dict[str, Any]]:
    if not url.startswith(("http://", "https://")):
        raise OSError("La URL del servicio de pagos debe ser http o https.")
    datos = json.dumps(cuerpo).encode() if cuerpo is not None else None
    pedido = urllib.request.Request(  # noqa: S310 - URL de la configuración, http(s) comprobado
        url,
        data=datos,
        method=metodo,
        headers={"Authorization": f"Bearer {token}", "Content-Type": "application/json"},
    )
    try:
        with urllib.request.urlopen(pedido, timeout=espera) as respuesta:  # noqa: S310
            return respuesta.status, json.loads(respuesta.read() or b"{}")
    except urllib.error.HTTPError as error:
        try:
            contenido = json.loads(error.read() or b"{}")
        except ValueError:
            contenido = {}
        return error.code, contenido


class CelularRemoto:
    def __init__(
        self,
        url: str,
        token: str,
        *,
        pedir: Pedido = pedir_http,
        pausa: Callable[[float], None] = time.sleep,
        reloj: Callable[[], float] = time.monotonic,
    ) -> None:
        self._url = url.rstrip("/")
        self._token = token
        self._pedir = pedir
        self._pausa = pausa
        self._reloj = reloj

    def conectado(self) -> bool:
        try:
            estado, cuerpo = self._pedir("GET", f"{self._url}/salud", self._token, None, 5)
        except OSError:
            return False
        return estado == 200 and bool(cuerpo.get("conectado"))

    # Los puertos

    def yapear(
        self, numero: str, importe: Decimal, clave: str, avance: Callable[[Paso], None]
    ) -> Constancia:
        datos = {"numero": numero, "importe": str(importe), "clave": clave}
        return constancia_de_dict(self._correr("yapear", datos, avance))

    def plinear(
        self,
        numero: str,
        importe: Decimal,
        entidad: str,
        clave: str,
        pin: str,
        avance: Callable[[Paso], None],
    ) -> Constancia:
        datos = {
            "numero": numero,
            "importe": str(importe),
            "entidad": entidad,
            "clave": clave,
            "pin": pin,
        }
        return constancia_de_dict(self._correr("plinear", datos, avance))

    def transferir(
        self,
        cuenta: str,
        importe: Decimal,
        titulares: tuple[str, ...],
        origen: str,
        clave: str,
        pin: str,
        avance: Callable[[Paso], None],
    ) -> Constancia:
        datos = {
            "cuenta": cuenta,
            "importe": str(importe),
            "titulares": list(titulares),
            "origen": origen,
            "clave": clave,
            "pin": pin,
        }
        return constancia_de_dict(self._correr("transferir", datos, avance))

    def titular_de(self, numero: str, pin: str) -> TitularBilletera:
        return titular_de_dict(self._correr("titular", {"numero": numero, "pin": pin}, None))

    def verificar_tarjeta(
        self, numero: str, vence_mes: int, vence_anio: int, cvv: str, clave: str, pin: str
    ) -> TarjetaVerificada | None:
        datos = {
            "numero": numero,
            "vence_mes": vence_mes,
            "vence_anio": vence_anio,
            "cvv": cvv,
            "clave": clave,
            "pin": pin,
        }
        return tarjeta_de_dict(self._correr("tarjeta", datos, None))

    def verificar_cuenta(self, numero: str, cci: str | None, clave: str, pin: str) -> str | None:
        datos = {"numero": numero, "cci": cci, "clave": clave, "pin": pin}
        titular = self._correr("cuenta", datos, None).get("titular")
        return str(titular) if titular else None

    # La operación

    def _iniciar(self, cuerpo: dict[str, Any]) -> None:
        """Hasta tres intentos con el mismo id: si el primero llegó, el servicio no la repite."""
        for intento in range(3):
            try:
                estado, respuesta = self._pedir(
                    "POST", f"{self._url}/operaciones", self._token, cuerpo, 15
                )
            except OSError:
                if intento == 2:
                    raise FalloCelular(
                        "SERVICIO_NO_DISPONIBLE",
                        "El servicio de pagos no respondió.",
                        en_duda=True,
                    ) from None
                self._pausa(1.0)
                continue
            if estado == 202 or estado == 200:
                return
            detalle = str(respuesta.get("detail", ""))
            if estado == 409 and detalle == "OCUPADO":
                raise FalloCelular("SERVICIO_OCUPADO", "El servicio de pagos está ocupado.")
            raise FalloCelular(
                "SERVICIO_RECHAZO",
                f"El servicio de pagos rechazó la operación ({estado} {detalle}).",
            )

    def _correr(
        self, tipo: str, datos: dict[str, Any], avance: Callable[[Paso], None] | None
    ) -> dict[str, Any]:
        operacion_id = uuid4().hex
        self._iniciar({"id": operacion_id, "tipo": tipo, "datos": datos})
        inicio = self._reloj()
        ultimo: Paso | None = None
        fallas = 0
        while True:
            self._pausa(1.0)
            try:
                estado, operacion = self._pedir(
                    "GET", f"{self._url}/operaciones/{operacion_id}", self._token, None, 10
                )
                if estado != 200:
                    raise OSError(f"HTTP {estado}")
                fallas = 0
            except OSError as error:
                fallas += 1
                logger.warning("Servicio de pagos sin respuesta (%s): %s", fallas, error)
                if fallas >= FALLAS_SEGUIDAS:
                    raise FalloCelular(
                        "SERVICIO_SIN_RESPUESTA",
                        "El servicio de pagos dejó de responder a mitad de la operación.",
                        en_duda=True,
                    ) from error
                continue
            paso = Paso(operacion["paso"])
            if avance is not None and paso != ultimo:
                avance(paso)
            ultimo = paso
            if operacion["estado"] == "listo":
                return dict(operacion["resultado"])
            if operacion["estado"] == "fallido":
                error_remoto = operacion.get("error") or {}
                raise FalloCelular(
                    str(error_remoto.get("codigo", "ERROR_INTERNO")),
                    str(error_remoto.get("mensaje", "El servicio de pagos falló.")),
                    en_duda=bool(error_remoto.get("en_duda")),
                )
            if self._reloj() - inicio > LIMITE_OPERACION:
                raise FalloCelular(
                    "SERVICIO_SIN_RESPUESTA",
                    "La operación tardó demasiado en el servicio de pagos.",
                    en_duda=True,
                )
