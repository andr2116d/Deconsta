"""Rutas del reporte mensual, para el gerente (403 SIN_PERMISO); el envío por correo, también para
sus asistentes.

`GET /reportes/mensual`: los doce meses que terminan en el actual, para el gráfico.
`GET /reportes/mensual/{mes}`: las cuotas que vencen en el mes «AAAA-MM» con su estado, y sus
cifras por entidad (quien cobra cada deuda).
`GET /reportes/mensual/{mes}/pdf`: el mismo reporte en PDF, para descargar.
`POST /reportes/mensual/{mes}/correo`: el PDF por correo, a quien lo envía o a las direcciones de
`para`.

Errores propios: 422 DATOS_INVALIDOS (mes mal escrito o fuera de rango, o correos inválidos), 429
DEMASIADAS_SOLICITUDES y 503 CORREO_NO_DISPONIBLE (el servidor no puede enviar correos ahora).
"""

from zoneinfo import ZoneInfo

from fastapi import APIRouter, Response
from fastapi.concurrency import run_in_threadpool

from app.acceso.infraestructura.http.dependencias import (
    ContenedorDep,
    GerenteDep,
    SesionHabilitadaDep,
)
from app.acceso.infraestructura.http.rutas import ERRORES
from app.contenedor import ahora_utc
from app.reportes.infraestructura.http.esquemas import (
    EnvioReporteEntrada,
    EnvioReporteSalida,
    ReporteMesSalida,
    SerieMensualSalida,
)
from app.reportes.infraestructura.pdf import nombre_archivo, pdf_del_reporte

router = APIRouter(prefix="/reportes", tags=["reportes"])


@router.get("/mensual", responses=ERRORES)
def serie(sesion: GerenteDep, contenedor: ContenedorDep) -> SerieMensualSalida:
    return SerieMensualSalida.desde(contenedor.consultar_serie_mensual.ejecutar(sesion))


@router.get("/mensual/{mes}", responses=ERRORES)
def mes(mes: str, sesion: GerenteDep, contenedor: ContenedorDep) -> ReporteMesSalida:
    return ReporteMesSalida.desde(contenedor.consultar_reporte_mes.ejecutar(sesion, mes))


@router.get("/mensual/{mes}/pdf", responses=ERRORES, response_class=Response)
async def pdf(mes: str, sesion: GerenteDep, contenedor: ContenedorDep) -> Response:
    reporte = await run_in_threadpool(contenedor.consultar_reporte_mes.ejecutar, sesion, mes)
    contenido = await run_in_threadpool(
        pdf_del_reporte, reporte, ahora_utc(), ZoneInfo(contenedor.config.timezone)
    )
    return Response(
        contenido,
        media_type="application/pdf",
        headers={
            "Content-Disposition": f'attachment; filename="{nombre_archivo(reporte.resumen.mes)}"',
            "Cache-Control": "no-store",
        },
    )


@router.post("/mensual/{mes}/correo", responses=ERRORES)
async def correo(
    mes: str, datos: EnvioReporteEntrada, sesion: SesionHabilitadaDep, contenedor: ContenedorDep
) -> EnvioReporteSalida:
    """El gerente y sus asistentes: sin direcciones, va al correo de quien lo envía."""
    enviado_a = await run_in_threadpool(
        contenedor.enviar_reporte_mes.ejecutar, sesion, mes, datos.para, datos.mensaje
    )
    return EnvioReporteSalida(enviado_a=enviado_a)
