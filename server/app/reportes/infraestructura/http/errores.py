from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse

from app.core.errores import respuesta_error
from app.reportes.dominio.errores import (
    CorreoNoDisponible,
    DestinatariosInvalidos,
    ErrorReporte,
    MesInvalido,
)

ESTADOS_HTTP: dict[type[ErrorReporte], int] = {
    MesInvalido: 422,
    DestinatariosInvalidos: 422,
    CorreoNoDisponible: 503,
}


async def manejar_error_reporte(_: Request, exc: Exception) -> JSONResponse:
    assert isinstance(exc, ErrorReporte)
    return respuesta_error(
        ESTADOS_HTTP.get(type(exc), 400), exc.codigo, exc.mensaje, campos=exc.campos
    )


def registrar_manejadores_reportes(app: FastAPI) -> None:
    app.add_exception_handler(ErrorReporte, manejar_error_reporte)
