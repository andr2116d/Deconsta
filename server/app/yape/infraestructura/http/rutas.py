"""Rutas de Pagar con Yape, Plin o transferencia BCP.

El gerente, solo sus billeteras digitales (`/cuenta/billeteras`, 403 SIN_PERMISO para la
asistente), todo en sobres como la tarjeta: listarlas, registrar o reemplazar una (`{tipo, numero,
clave}`; la clave solo para Yape) y quitarla. La clave nunca se devuelve.

La asistente, el yapeo (403 SIN_PERMISO para el gerente), solo con YAPE_HABILITADO=true en la PC
donde está conectado el celular (404 YAPE_NO_DISPONIBLE):

- `GET /yape/destinos/{deuda_id}?cuota=`: a quién y cuánto se yapearía la cuota (o la primera sin
  pagar), con qué medio (`billetera`: yape, plin o bcp), si el celular está conectado y si el
  gerente configuró ese medio. 404 SIN_DESTINO_YAPE si no la cobra un proveedor con Yape, Plin o
  cuenta del BCP en soles.
- `POST /yape/yapeos` (`deuda_id`, `cuota`): empieza el yapeo y responde 202; se sigue con
  `GET /yape/yapeos/{id}` hasta que el paso sea «listo» o «fallido». 409 YAPEO_EN_CURSO,
  CUOTA_YA_YAPEADA y YAPE_SIN_CONFIGURAR; 403 REGISTRO_PAGOS_BLOQUEADO.
- `POST /yape/yapeos/{id}/pago`: registra el pago de la cuota con la constancia, confirmado.
- `GET /yape/yapeos/{id}/captura`: la constancia, si no se pudo subir como voucher.
"""

from datetime import datetime
from decimal import Decimal
from typing import Any
from uuid import UUID

from fastapi import APIRouter, FastAPI, Request, Response, status
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field

from app.acceso.infraestructura.http.dependencias import (
    ContenedorDep,
    GerenteDep,
    SesionHabilitadaDep,
)
from app.acceso.infraestructura.http.rutas import ERRORES
from app.core.errores import respuesta_error
from app.core.sobre_http import ClaveSobreDep, SobreEntrada, SobreSalida
from app.documentos.infraestructura.http.rutas import CSP_ARCHIVO
from app.pagos.infraestructura.http.esquemas import PagoSalida
from app.proveedores.dominio.modelos import Billetera
from app.yape.dominio.errores import (
    BilleteraNoRegistrada,
    CuentaPropia,
    CuotaYaYapeada,
    DatosBilleteraInvalidos,
    ErrorYape,
    RegistroPagosBloqueado,
    SinDestinoYape,
    VerificacionFallida,
    YapeNoDisponible,
    YapeoEnCurso,
    YapeoNoEncontrado,
    YapeoSinPago,
    YapeSinConfigurar,
)
from app.yape.dominio.modelos import BilleteraGuardada, Destino, Envio, Paso, Yapeo

router = APIRouter(tags=["yape"])

SOBRE_BILLETERA = "billetera"


def billeteras_salida(billeteras: list[BilleteraGuardada], habilitado: bool) -> dict[str, Any]:
    """Las billeteras del gerente, sin la clave: solo si la tiene. `habilitado`: si esta PC tiene
    Pagar con Yape encendido."""
    return {
        "billeteras": [
            {
                "tipo": b.tipo,
                "numero": b.numero,
                "con_clave": b.con_clave,
                "registrada_en": b.registrada_en.isoformat(),
            }
            for b in billeteras
        ],
        "habilitado": habilitado,
    }


class DestinoSalida(BaseModel):
    deuda_id: UUID
    cuota: int
    concepto: str
    proveedor: str
    numero: str
    importe: Decimal
    # Con qué se paga: «yape» con Yape, «plin» desde BBVA, «bcp» transferencia a terceros BCP.
    billetera: str
    conectado: bool
    configurado: bool

    @classmethod
    def desde(cls, destino: Destino, conectado: bool, configurado: bool) -> "DestinoSalida":
        return cls(
            deuda_id=destino.deuda_id,
            cuota=destino.cuota,
            concepto=destino.concepto,
            proveedor=destino.proveedor,
            numero=destino.numero_visible,
            importe=destino.importe,
            billetera=destino.billetera,
            conectado=conectado,
            configurado=configurado,
        )


class YapeoEntrada(BaseModel):
    deuda_id: UUID
    cuota: int = Field(ge=1, le=360)


class YapeoSalida(BaseModel):
    id: UUID
    deuda_id: UUID
    cuota: int
    proveedor: str
    numero: str
    importe: Decimal
    billetera: str
    paso: Paso
    envio: Envio
    destinatario: str | None
    # El número de operación que mostró el banco, si lo leyó (BCP).
    operacion: str | None
    comprobante_id: UUID | None
    pago_id: UUID | None
    captura: bool
    error_codigo: str | None
    error_mensaje: str | None
    avisos: list[str]
    iniciado_en: datetime
    terminado_en: datetime | None

    @classmethod
    def desde(cls, yapeo: Yapeo) -> "YapeoSalida":
        destino = yapeo.destino
        return cls(
            id=yapeo.id,
            deuda_id=destino.deuda_id,
            cuota=destino.cuota,
            proveedor=destino.proveedor,
            numero=destino.numero_visible,
            importe=destino.importe,
            billetera=destino.billetera,
            paso=yapeo.paso,
            envio=yapeo.envio,
            destinatario=yapeo.destinatario,
            operacion=yapeo.operacion,
            comprobante_id=yapeo.comprobante_id,
            pago_id=yapeo.pago_id,
            captura=yapeo.captura is not None,
            error_codigo=yapeo.error_codigo,
            error_mensaje=yapeo.error_mensaje,
            avisos=list(yapeo.avisos),
            iniciado_en=yapeo.iniciado_en,
            terminado_en=yapeo.terminado_en,
        )


def _sellar(contenedor: Any, contenido: object, clave: str, cuenta: UUID) -> SobreSalida:
    return SobreSalida.desde(
        contenedor.sobres.sellar(contenido, clave, SOBRE_BILLETERA, str(cuenta))
    )


@router.get("/cuenta/billeteras", responses=ERRORES)
def listar_billeteras(
    sesion: GerenteDep, contenedor: ContenedorDep, clave: ClaveSobreDep
) -> SobreSalida:
    yapeos = contenedor.yapeos
    contenido = billeteras_salida(yapeos.billeteras(sesion), yapeos.habilitado)
    return _sellar(contenedor, contenido, clave, sesion.usuario.id)


@router.post("/cuenta/billeteras", responses=ERRORES)
def guardar_billetera(
    entrada: SobreEntrada, sesion: GerenteDep, contenedor: ContenedorDep, clave: ClaveSobreDep
) -> SobreSalida:
    """El celular y la clave llegan en un sobre: no se leen en registros ni en el navegador. Con
    el celular de pagos, una billetera nueva se verifica en Sip antes de guardarse (tarda lo que
    tarda Sip): 422 si no está a nombre del gerente, 503 VERIFICACION_FALLIDA si no se pudo."""
    cuenta = sesion.usuario.id
    datos: dict[str, Any] = contenedor.sobres.abrir(entrada.sobre(), SOBRE_BILLETERA, str(cuenta))
    yapeos = contenedor.yapeos
    contenido = billeteras_salida(yapeos.guardar_billetera(sesion, datos), yapeos.habilitado)
    return _sellar(contenedor, contenido, clave, cuenta)


@router.post(
    "/cuenta/billeteras/{tipo}/eliminacion",
    status_code=status.HTTP_204_NO_CONTENT,
    responses=ERRORES,
)
def quitar_billetera(tipo: Billetera, sesion: GerenteDep, contenedor: ContenedorDep) -> Response:
    contenedor.yapeos.quitar_billetera(sesion, tipo.value)
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.get("/yape/destinos/{deuda_id}", responses=ERRORES)
async def consultar_destino(
    deuda_id: UUID,
    sesion: SesionHabilitadaDep,
    contenedor: ContenedorDep,
    cuota: int | None = None,
) -> DestinoSalida:
    yapeos = contenedor.yapeos
    destino = await run_in_threadpool(yapeos.destino, sesion, deuda_id, cuota)
    conectado = await run_in_threadpool(yapeos.conectado, sesion)
    configurado = await run_in_threadpool(yapeos.configurado, sesion, destino.billetera)
    return DestinoSalida.desde(destino, conectado, configurado)


@router.post("/yape/yapeos", status_code=status.HTTP_202_ACCEPTED, responses=ERRORES)
async def iniciar_yapeo(
    entrada: YapeoEntrada, sesion: SesionHabilitadaDep, contenedor: ContenedorDep
) -> YapeoSalida:
    yapeo = await run_in_threadpool(
        contenedor.yapeos.iniciar, sesion, entrada.deuda_id, entrada.cuota
    )
    return YapeoSalida.desde(yapeo)


@router.get("/yape/yapeos/{yapeo_id}", responses=ERRORES)
def consultar_yapeo(
    yapeo_id: UUID, sesion: SesionHabilitadaDep, contenedor: ContenedorDep
) -> YapeoSalida:
    return YapeoSalida.desde(contenedor.yapeos.consultar(sesion, yapeo_id))


@router.post("/yape/yapeos/{yapeo_id}/pago", status_code=status.HTTP_201_CREATED, responses=ERRORES)
def registrar_pago_yapeo(
    yapeo_id: UUID, sesion: SesionHabilitadaDep, contenedor: ContenedorDep
) -> PagoSalida:
    return PagoSalida.desde(contenedor.yapeos.registrar_pago(sesion, yapeo_id), gerente=False)


@router.get("/yape/yapeos/{yapeo_id}/captura", responses=ERRORES)
def captura_yapeo(
    yapeo_id: UUID, sesion: SesionHabilitadaDep, contenedor: ContenedorDep
) -> Response:
    yapeo = contenedor.yapeos.consultar(sesion, yapeo_id)
    captura = contenedor.yapeos.captura(sesion, yapeo_id)
    formato = yapeo.captura_formato
    tipo = {"jpg": "image/jpeg", "pdf": "application/pdf"}.get(formato, "image/png")
    return Response(
        captura,
        media_type=tipo,
        headers={
            "Content-Disposition": (
                f'inline; filename="constancia-{yapeo.destino.billetera}.{formato}"'
            ),
            "Content-Security-Policy": CSP_ARCHIVO,
            "Cache-Control": "no-store",
        },
    )


ESTADOS_HTTP: dict[type[ErrorYape], int] = {
    YapeNoDisponible: 404,
    SinDestinoYape: 404,
    YapeoNoEncontrado: 404,
    YapeoEnCurso: 409,
    CuotaYaYapeada: 409,
    YapeSinConfigurar: 409,
    YapeoSinPago: 409,
    CuentaPropia: 409,
    VerificacionFallida: 503,
    RegistroPagosBloqueado: 403,
    DatosBilleteraInvalidos: 422,
    BilleteraNoRegistrada: 404,
}


async def manejar_error_yape(_: Request, exc: Exception) -> JSONResponse:
    assert isinstance(exc, ErrorYape)
    return respuesta_error(
        ESTADOS_HTTP.get(type(exc), 400), exc.codigo, exc.mensaje, campos=exc.campos
    )


def registrar_manejadores_yape(app: FastAPI) -> None:
    app.add_exception_handler(ErrorYape, manejar_error_yape)
