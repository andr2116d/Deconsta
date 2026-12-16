"""El servicio de pagos: corre en la Mac donde está conectado el celular y es lo único que lo
maneja.

La API de Deconsta (en AWS) no toca ADB: le encarga cada operación a este servicio por Tailscale,
con un token. Una operación es un pago (yapear, plinear, transferir), la verificación de una
billetera en Sip (titular) o la de la tarjeta o la cuenta del gerente en su banca por internet
(tarjeta, cuenta).
Tarda lo que tarda la app del banco, así que corre en un hilo y la API consulta por dónde va hasta
que termina.

- `GET /salud`: si el celular está conectado.
- `POST /operaciones` (`{id, tipo, datos}`): la empieza y responde 202. El `id` lo pone la API: si
  repite la llamada (un corte de red), recibe la misma operación y el pago no se hace dos veces.
  409 OCUPADO si el celular está en otra operación: hay uno solo.
- `GET /operaciones/{id}`: `paso`, `estado` (en_curso, listo, fallido), `resultado` y `error`.

Las claves del gerente y los datos de su tarjeta llegan en cada operación por el túnel cifrado de
Tailscale y no se guardan: ni en disco ni en las operaciones que se recuerdan (de la tarjeta solo se
devuelve si es suya y su cuenta asociada). La clave de Sip es la de este celular y vive en
la configuración de la Mac (SIP_CLAVE).

    uv run uvicorn app.yape.infraestructura.servicio:crear_desde_configuracion --factory \\
        --host 100.108.245.0 --port 8765
"""

import base64
import hmac
import logging
import threading
from collections import OrderedDict
from collections.abc import Callable
from dataclasses import dataclass, field
from decimal import Decimal, InvalidOperation
from typing import Any

from fastapi import FastAPI, Header, HTTPException, Response, status
from pydantic import BaseModel, Field

from app.proveedores.dominio.modelos import TarjetaVerificada
from app.yape.dominio.errores import FalloCelular
from app.yape.dominio.modelos import Constancia, Paso, TitularBilletera
from app.yape.dominio.puertos import CelularBcp, CelularPlin, CelularYape, VerificadorBilleteras

logger = logging.getLogger(__name__)

TIPOS = ("yapear", "plinear", "transferir", "titular", "tarjeta", "cuenta")
# Las operaciones terminadas que se recuerdan, para que la API las lea aunque tarde.
RECORDADAS = 100
# Pasos desde los que, si algo falla sin respuesta del banco, el dinero pudo salir.
PASOS_EN_DUDA = (Paso.ENVIANDO, Paso.CONSTANCIA)


def constancia_a_dict(constancia: Constancia) -> dict[str, Any]:
    return {
        "imagen": base64.b64encode(constancia.imagen).decode(),
        "formato": constancia.formato,
        "destinatario": constancia.destinatario,
        "importe": str(constancia.importe) if constancia.importe is not None else None,
        "operacion": constancia.operacion,
    }


def constancia_de_dict(datos: dict[str, Any]) -> Constancia:
    importe = datos.get("importe")
    return Constancia(
        imagen=base64.b64decode(datos["imagen"]),
        destinatario=datos.get("destinatario"),
        importe=Decimal(importe) if importe is not None else None,
        formato=datos.get("formato") or "png",
        operacion=datos.get("operacion"),
    )


def titular_a_dict(titular: TitularBilletera) -> dict[str, Any]:
    return {"nombre": titular.nombre, "destinos": list(titular.destinos)}


def titular_de_dict(datos: dict[str, Any]) -> TitularBilletera:
    return TitularBilletera(datos.get("nombre"), tuple(datos.get("destinos") or ()))


def tarjeta_a_dict(tarjeta: TarjetaVerificada | None) -> dict[str, Any]:
    if tarjeta is None:
        return {"suya": False}
    return {
        "suya": True,
        "cuenta_ultimos": tarjeta.cuenta_ultimos,
        "cuenta_nombre": tarjeta.cuenta_nombre,
        "titular": tarjeta.titular,
    }


def tarjeta_de_dict(datos: dict[str, Any]) -> TarjetaVerificada | None:
    if not datos.get("suya"):
        return None
    return TarjetaVerificada(
        datos.get("cuenta_ultimos"), datos.get("cuenta_nombre"), datos.get("titular")
    )


def _entero(datos: dict[str, Any], campo: str) -> int:
    valor = datos.get(campo)
    if not isinstance(valor, int) or isinstance(valor, bool):
        raise ValueError(campo)
    return valor


@dataclass
class Operacion:
    id: str
    tipo: str
    paso: Paso = Paso.ABRIENDO
    estado: str = "en_curso"
    resultado: dict[str, Any] | None = None
    error: dict[str, Any] | None = None
    # Lo que la ejecuta; se descarta al terminar, con las claves que llevaba.
    tarea: Callable[[Callable[[Paso], None]], dict[str, Any]] | None = field(
        default=None, repr=False
    )

    def publica(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "tipo": self.tipo,
            "paso": self.paso.value,
            "estado": self.estado,
            "resultado": self.resultado,
            "error": self.error,
        }


class PedidoOperacion(BaseModel):
    id: str = Field(min_length=8, max_length=64, pattern=r"^[A-Za-z0-9-]+$")
    tipo: str
    datos: dict[str, Any]


@dataclass
class Celulares:
    """Lo que sabe hacer el celular de esta Mac."""

    yape: CelularYape
    plin: CelularPlin
    bcp: CelularBcp
    sip: VerificadorBilleteras


def _importe(datos: dict[str, Any]) -> Decimal:
    try:
        importe = Decimal(str(datos["importe"]))
    except (KeyError, InvalidOperation) as error:
        raise ValueError("importe") from error
    if importe <= 0:
        raise ValueError("importe")
    return importe


def _texto(datos: dict[str, Any], campo: str) -> str:
    valor = datos.get(campo)
    if not isinstance(valor, str):
        raise ValueError(campo)
    return valor


def tarea_de(
    celulares: Celulares, tipo: str, datos: dict[str, Any]
) -> Callable[[Callable[[Paso], None]], dict[str, Any]]:
    """Qué hace la operación, validada antes de empezar. Lanza ValueError con el campo malo."""
    if tipo == "yapear":
        numero, importe, clave = _texto(datos, "numero"), _importe(datos), _texto(datos, "clave")
        return lambda avance: constancia_a_dict(
            celulares.yape.yapear(numero, importe, clave, avance)
        )
    if tipo == "plinear":
        numero, importe = _texto(datos, "numero"), _importe(datos)
        entidad, clave, pin = (_texto(datos, c) for c in ("entidad", "clave", "pin"))
        return lambda avance: constancia_a_dict(
            celulares.plin.plinear(numero, importe, entidad, clave, pin, avance)
        )
    if tipo == "transferir":
        cuenta, importe = _texto(datos, "cuenta"), _importe(datos)
        origen, clave, pin = (_texto(datos, c) for c in ("origen", "clave", "pin"))
        titulares = datos.get("titulares")
        if not isinstance(titulares, list) or not all(isinstance(t, str) for t in titulares):
            raise ValueError("titulares")
        nombres = tuple(titulares)
        return lambda avance: constancia_a_dict(
            celulares.bcp.transferir(cuenta, importe, nombres, origen, clave, pin, avance)
        )
    if tipo == "titular":
        numero, pin = _texto(datos, "numero"), _texto(datos, "pin")
        return lambda _avance: titular_a_dict(celulares.sip.titular_de(numero, pin))
    if tipo == "tarjeta":
        numero, cvv, clave, pin = (_texto(datos, c) for c in ("numero", "cvv", "clave", "pin"))
        mes, anio = _entero(datos, "vence_mes"), _entero(datos, "vence_anio")
        return lambda _avance: tarjeta_a_dict(
            celulares.bcp.verificar_tarjeta(numero, mes, anio, cvv, clave, pin)
        )
    if tipo == "cuenta":
        numero, clave, pin = (_texto(datos, c) for c in ("numero", "clave", "pin"))
        cci = datos.get("cci")
        if cci is not None and not isinstance(cci, str):
            raise ValueError("cci")
        return lambda _avance: {
            "titular": celulares.bcp.verificar_cuenta(numero, cci, clave, pin),
        }
    raise ValueError("tipo")


def en_hilo(tarea: Callable[[], None]) -> None:
    threading.Thread(target=tarea, name="operacion-celular", daemon=True).start()


def crear_servicio(
    token: str,
    celulares: Celulares,
    conectado: Callable[[], bool],
    *,
    lanzar: Callable[[Callable[[], None]], None] = en_hilo,
) -> FastAPI:
    if len(token) < 24:
        raise ValueError("El token del servicio de pagos debe tener al menos 24 caracteres.")
    app = FastAPI(title="Servicio de pagos de Deconsta", docs_url=None, redoc_url=None)
    candado = threading.Lock()
    operaciones: OrderedDict[str, Operacion] = OrderedDict()

    def autorizar(autorizacion: str | None) -> None:
        esperado = f"Bearer {token}"
        if not autorizacion or not hmac.compare_digest(autorizacion, esperado):
            raise HTTPException(status.HTTP_401_UNAUTHORIZED, "NO_AUTORIZADO")

    def correr(operacion: Operacion) -> None:
        tarea = operacion.tarea
        assert tarea is not None

        def avance(paso: Paso) -> None:
            operacion.paso = paso

        try:
            operacion.resultado = tarea(avance)
            operacion.estado = "listo"
        except FalloCelular as error:
            operacion.error = {
                "codigo": error.codigo,
                "mensaje": error.mensaje,
                "en_duda": error.en_duda,
            }
            operacion.estado = "fallido"
            logger.warning("Operación %s detenida: %s", operacion.id, error.codigo)
        except Exception:
            logger.exception("Operación %s: error inesperado", operacion.id)
            operacion.error = {
                "codigo": "ERROR_INTERNO",
                "mensaje": "El servicio de pagos se detuvo por un error inesperado.",
                "en_duda": operacion.paso in PASOS_EN_DUDA,
            }
            operacion.estado = "fallido"
        finally:
            operacion.tarea = None

    @app.get("/salud")
    def salud(authorization: str | None = Header(default=None)) -> dict[str, bool]:
        autorizar(authorization)
        return {"conectado": conectado()}

    @app.post("/operaciones", status_code=status.HTTP_202_ACCEPTED)
    def iniciar(
        pedido: PedidoOperacion, authorization: str | None = Header(default=None)
    ) -> dict[str, Any]:
        autorizar(authorization)
        with candado:
            existente = operaciones.get(pedido.id)
            if existente is not None:
                if existente.tipo != pedido.tipo:
                    raise HTTPException(status.HTTP_409_CONFLICT, "ID_REPETIDO")
                return existente.publica()
            if any(o.estado == "en_curso" for o in operaciones.values()):
                raise HTTPException(status.HTTP_409_CONFLICT, "OCUPADO")
            if pedido.tipo not in TIPOS:
                raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, "TIPO_INVALIDO")
            try:
                tarea = tarea_de(celulares, pedido.tipo, pedido.datos)
            except ValueError as error:
                raise HTTPException(
                    status.HTTP_422_UNPROCESSABLE_CONTENT, f"DATO_INVALIDO:{error}"
                ) from error
            operacion = Operacion(pedido.id, pedido.tipo, tarea=tarea)
            operaciones[pedido.id] = operacion
            while len(operaciones) > RECORDADAS:
                operaciones.popitem(last=False)
        lanzar(lambda: correr(operacion))
        return operacion.publica()

    @app.get("/operaciones/{operacion_id}")
    def consultar(
        operacion_id: str, authorization: str | None = Header(default=None)
    ) -> dict[str, Any]:
        autorizar(authorization)
        operacion = operaciones.get(operacion_id)
        if operacion is None:
            raise HTTPException(status.HTTP_404_NOT_FOUND, "NO_ENCONTRADA")
        return operacion.publica()

    @app.get("/", include_in_schema=False)
    def raiz() -> Response:
        return Response(status_code=status.HTTP_404_NOT_FOUND)

    return app


def crear_desde_configuracion() -> FastAPI:
    """El servicio de la Mac, con el celular de su configuración (YAPE_ADB, YAPE_SERIAL,
    SIP_CLAVE, SERVICIO_PAGOS_TOKEN)."""
    from app.core.config import settings
    from app.yape.infraestructura.adb import CelularAdb
    from app.yape.infraestructura.bbva import CelularBbva
    from app.yape.infraestructura.bcp import CelularBcp
    from app.yape.infraestructura.guia import guia_de
    from app.yape.infraestructura.sip import CelularSip

    if settings.servicio_pagos_token is None:
        raise RuntimeError("Falta SERVICIO_PAGOS_TOKEN en la configuración de la Mac.")
    comunes: dict[str, Any] = {
        "adb": settings.yape_adb,
        "serial": settings.yape_serial,
        "guia": guia_de(settings),
    }
    respaldo = settings.sip_clave.get_secret_value() if settings.sip_clave else None
    yape = CelularAdb(clave_respaldo=respaldo, **comunes)
    celulares = Celulares(
        yape=yape,
        plin=CelularBbva(**comunes),
        bcp=CelularBcp(
            pin_respaldo=settings.sip_clave.get_secret_value() if settings.sip_clave else None,
            **comunes,
        ),
        sip=CelularSip(
            clave=settings.sip_clave.get_secret_value() if settings.sip_clave else None,
            **comunes,
        ),
    )
    return crear_servicio(
        settings.servicio_pagos_token.get_secret_value(), celulares, yape.conectado
    )
