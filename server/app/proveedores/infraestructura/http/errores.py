from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse

from app.core.errores import respuesta_error
from app.proveedores.dominio.errores import (
    ContrasenaIncorrecta,
    CuentaAjena,
    CuentaPagoNoRegistrada,
    DatosCuentaInvalidos,
    DatosProveedorInvalidos,
    DatosTarjetaInvalidos,
    ErrorProveedores,
    LimiteProveedores,
    ProveedorDuplicado,
    ProveedorNoEncontrado,
    TarjetaAjena,
    TarjetaNoRegistrada,
    VerificacionCuentaFallida,
    VerificacionTarjetaFallida,
)

ESTADOS_HTTP: dict[type[ErrorProveedores], int] = {
    DatosProveedorInvalidos: 422,
    DatosTarjetaInvalidos: 422,
    DatosCuentaInvalidos: 422,
    CuentaPagoNoRegistrada: 404,
    ContrasenaIncorrecta: 422,
    ProveedorNoEncontrado: 404,
    TarjetaNoRegistrada: 404,
    TarjetaAjena: 422,
    VerificacionTarjetaFallida: 503,
    CuentaAjena: 422,
    VerificacionCuentaFallida: 503,
    ProveedorDuplicado: 409,
    LimiteProveedores: 409,
}


async def manejar_error_proveedores(request: Request, exc: Exception) -> JSONResponse:
    assert isinstance(exc, ErrorProveedores)
    return respuesta_error(
        ESTADOS_HTTP.get(type(exc), 400), exc.codigo, exc.mensaje, campos=exc.campos
    )


def registrar_manejadores_proveedores(app: FastAPI) -> None:
    app.add_exception_handler(ErrorProveedores, manejar_error_proveedores)
