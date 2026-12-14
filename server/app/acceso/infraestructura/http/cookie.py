from datetime import UTC, datetime

from fastapi import Response

from app.core.config import Settings


def poner_cookie_sesion(
    respuesta: Response, config: Settings, token: str, expira_en: datetime, recordar: bool
) -> None:
    """Una sesión recordada sobrevive al cierre del navegador (y a apagar el equipo) hasta su
    vencimiento; las demás se borran al cerrar el navegador."""
    respuesta.set_cookie(
        config.cookie_sesion_nombre,
        token,
        max_age=int((expira_en - datetime.now(UTC)).total_seconds()) if recordar else None,
        httponly=True,
        secure=config.cookie_segura,
        samesite="strict",
        path="/api",
    )


def borrar_cookie_sesion(respuesta: Response, config: Settings) -> None:
    """Borra la cookie de sesión con los mismos atributos con que se creó: así el navegador la
    reconoce como la misma y no queda una copia con otras reglas."""
    respuesta.delete_cookie(
        config.cookie_sesion_nombre,
        path="/api",
        secure=config.cookie_segura,
        httponly=True,
        samesite="strict",
    )
