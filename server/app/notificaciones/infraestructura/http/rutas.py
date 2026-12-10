"""Rutas de las notificaciones. Cada cuenta con la incorporación completa ve y marca solo las suyas;
una notificación de otra cuenta responde 404 NOTIFICACION_NO_ENCONTRADA.

`GET /notificaciones/flujo` es un flujo de eventos (Server-Sent Events): envía `notificacion` con el
id de cada nueva y un comentario de latido cada 20 segundos para que los proxys no corten la
conexión. Cada minuto vuelve a comprobar la sesión: si se cerró o venció, termina el flujo.

`/notificaciones/dispositivo`: avisos en el dispositivo (Web Push). `GET .../clave` entrega la clave
pública VAPID (null si el servidor no los tiene configurados); `POST` guarda la suscripción del
navegador y `POST .../baja` la quita. Una suscripción mal formada responde 422 DATOS_INVALIDOS.
"""

import time
from collections.abc import AsyncIterator
from uuid import UUID

from fastapi import APIRouter, Request, status
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import StreamingResponse

from app.acceso.dominio.errores import ErrorAcceso
from app.acceso.infraestructura.http.dependencias import ContenedorDep, SesionHabilitadaDep
from app.acceso.infraestructura.http.rutas import ERRORES
from app.notificaciones.infraestructura.http.esquemas import (
    BajaSuscripcionEntrada,
    BandejaSalida,
    ClavePushSalida,
    MarcadasSalida,
    SuscripcionEntrada,
)

router = APIRouter(prefix="/notificaciones", tags=["notificaciones"])

LATIDO_SEGUNDOS = 20
REVISION_SESION_SEGUNDOS = 60


@router.get("", responses=ERRORES)
def listar(sesion: SesionHabilitadaDep, contenedor: ContenedorDep) -> BandejaSalida:
    return BandejaSalida.desde(contenedor.listar_notificaciones.ejecutar(sesion))


@router.post("/lectura", responses=ERRORES)
def marcar_todas(sesion: SesionHabilitadaDep, contenedor: ContenedorDep) -> MarcadasSalida:
    return MarcadasSalida(marcadas=contenedor.marcar_todas_leidas.ejecutar(sesion))


@router.post(
    "/{notificacion_id}/lectura", status_code=status.HTTP_204_NO_CONTENT, responses=ERRORES
)
def marcar(notificacion_id: UUID, sesion: SesionHabilitadaDep, contenedor: ContenedorDep) -> None:
    contenedor.marcar_leida.ejecutar(sesion, notificacion_id)


@router.get("/dispositivo/clave", responses=ERRORES)
def clave_dispositivo(_: SesionHabilitadaDep, contenedor: ContenedorDep) -> ClavePushSalida:
    """La clave pública VAPID para suscribir este navegador a los avisos en el dispositivo."""
    return ClavePushSalida(clave_publica=contenedor.consultar_clave_push.ejecutar())


@router.post("/dispositivo", status_code=status.HTTP_204_NO_CONTENT, responses=ERRORES)
def suscribir_dispositivo(
    entrada: SuscripcionEntrada, sesion: SesionHabilitadaDep, contenedor: ContenedorDep
) -> None:
    """Guarda la suscripción de este navegador: desde ahora recibe los avisos de la cuenta,
    como las cuotas que vencen hoy, aunque la aplicación esté cerrada."""
    contenedor.suscribir_dispositivo.ejecutar(
        sesion, entrada.endpoint, entrada.keys.p256dh, entrada.keys.auth
    )


@router.post("/dispositivo/baja", status_code=status.HTTP_204_NO_CONTENT, responses=ERRORES)
def quitar_dispositivo(
    entrada: BajaSuscripcionEntrada, sesion: SesionHabilitadaDep, contenedor: ContenedorDep
) -> None:
    contenedor.quitar_dispositivo.ejecutar(sesion, entrada.endpoint)


@router.get("/flujo", responses=ERRORES)
async def flujo(
    request: Request, sesion: SesionHabilitadaDep, contenedor: ContenedorDep
) -> StreamingResponse:
    token = request.cookies.get(contenedor.config.cookie_sesion_nombre)

    async def sesion_vigente() -> bool:
        try:
            await run_in_threadpool(contenedor.autenticar.ejecutar, token)
        except ErrorAcceso:
            return False
        return True

    async def eventos() -> AsyncIterator[str]:
        # La sugerencia de reconexión va primero: si la conexión se corta, el navegador vuelve.
        yield "retry: 5000\n\n"
        ultimo_latido = ultima_revision = time.monotonic()
        async for aviso in contenedor.suscriptor_avisos.escuchar(sesion.usuario.id):
            if await request.is_disconnected():
                break
            ahora = time.monotonic()
            if ahora - ultima_revision >= REVISION_SESION_SEGUNDOS:
                if not await sesion_vigente():
                    break
                ultima_revision = ahora
            if aviso:
                yield f"event: notificacion\ndata: {aviso}\n\n"
            elif ahora - ultimo_latido >= LATIDO_SEGUNDOS:
                yield ": latido\n\n"
                ultimo_latido = ahora

    return StreamingResponse(
        eventos(),
        media_type="text/event-stream",
        # Sin búfer en proxys como Caddy o Nginx: cada evento sale en cuanto se genera.
        headers={"X-Accel-Buffering": "no"},
    )
