"""En modo prueba (app.reglas.aplicacion.modo_prueba) se aceptan documentos y vouchers inventados:
lo que haría rechazarlos por alteración o por no parecer lo que son se sigue mostrando, pero como
aviso. Lo que se conserva (que se lea, el monto y la fecha) sigue bloqueando."""

from collections.abc import Iterable
from dataclasses import replace

from app.documentos.dominio.modelos import Riesgo, Senal

AVISO_PRUEBA = " En modo prueba no bloquea."


def relajar(senales: Iterable[Senal], conservar: frozenset[str]) -> list[Senal]:
    """Las señales de riesgo alto pasan a riesgo medio, salvo las de `conservar`."""
    return [
        replace(s, riesgo=Riesgo.MEDIO, detalle=f"{s.detalle}{AVISO_PRUEBA}")
        if s.riesgo is Riesgo.ALTO and s.codigo not in conservar
        else s
        for s in senales
    ]
