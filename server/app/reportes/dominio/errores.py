"""Errores de los reportes, con un código estable y un mensaje que dice qué corregir."""

from collections.abc import Mapping


class ErrorReporte(Exception):
    codigo = "ERROR_REPORTE"
    mensaje = "No pudimos preparar el reporte."

    def __init__(self, mensaje: str | None = None, campos: Mapping[str, str] | None = None) -> None:
        self.mensaje = mensaje or self.mensaje
        self.campos = dict(campos or {})
        super().__init__(self.mensaje)


class MesInvalido(ErrorReporte):
    codigo = "DATOS_INVALIDOS"
    mensaje = "Elige un mes válido."
