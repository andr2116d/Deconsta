"""Casos de uso de los reportes: la serie del año para el gráfico y el detalle de un mes. Solo el
gerente: la ruta lo exige."""

import re
from collections.abc import Callable
from datetime import date
from zoneinfo import ZoneInfo

from app.acceso.aplicacion.autenticar import SesionActiva
from app.acceso.dominio.puertos import Reloj
from app.categorias.aplicacion.categorias import espacio_de
from app.core.fechas import fin_de_mes, sumar_meses
from app.reportes.dominio.errores import MesInvalido
from app.reportes.dominio.modelos import (
    MESES_SERIE,
    ReporteMes,
    ResumenMes,
    SerieMensual,
)
from app.reportes.dominio.puertos import UnidadReportes

# Hasta cuántos meses después del actual se puede consultar: lo que ya está registrado y vence.
MESES_ADELANTE = 12
PRIMER_ANIO = 2000


def mes_de(texto: str, hoy: date) -> date:
    """El primer día del mes «AAAA-MM»; dentro de lo que el espacio puede tener registrado."""
    if not re.fullmatch(r"\d{4}-(0[1-9]|1[0-2])", texto):
        raise MesInvalido(campos={"mes": "Escribe el mes como AAAA-MM, por ejemplo 2026-12."})
    mes = date(int(texto[:4]), int(texto[5:]), 1)
    if mes.year < PRIMER_ANIO or mes > sumar_meses(hoy, MESES_ADELANTE):
        raise MesInvalido(campos={"mes": "Ese mes está fuera del rango del reporte."})
    return mes


class _OperacionReportes:
    def __init__(self, unidad: Callable[[], UnidadReportes], reloj: Reloj, zona: ZoneInfo) -> None:
        self._unidad = unidad
        self._reloj = reloj
        self._zona = zona

    def _hoy(self) -> date:
        return self._reloj().astimezone(self._zona).date()


class ConsultarSerieMensual(_OperacionReportes):
    def ejecutar(self, sesion: SesionActiva) -> SerieMensual:
        """Cada uno de los últimos doce meses, del más antiguo al actual, aunque no tenga cuotas."""
        hoy = self._hoy()
        primero = sumar_meses(hoy, -(MESES_SERIE - 1))
        with self._unidad() as uow:
            cuotas = uow.reportes.cuotas_entre(espacio_de(sesion), primero, fin_de_mes(hoy), hoy)
        meses = []
        for i in range(MESES_SERIE):
            mes = sumar_meses(primero, i)
            del_mes = [c for c in cuotas if c.vence_el.replace(day=1) == mes]
            meses.append(ResumenMes.de(mes, del_mes))
        return SerieMensual(hoy, meses)


class ConsultarReporteMes(_OperacionReportes):
    def ejecutar(self, sesion: SesionActiva, texto_mes: str) -> ReporteMes:
        hoy = self._hoy()
        mes = mes_de(texto_mes, hoy)
        gerente_id = espacio_de(sesion)
        with self._unidad() as uow:
            cuotas = uow.reportes.cuotas_entre(gerente_id, mes, fin_de_mes(mes), hoy)
            atrasadas = uow.reportes.sin_pagar_antes(gerente_id, mes, hoy)
            previo = sumar_meses(mes, -1)
            anterior = ResumenMes.de(
                previo, uow.reportes.cuotas_entre(gerente_id, previo, fin_de_mes(previo), hoy)
            )
            nombres = {}
            for cuenta_id in {c.pagado_por for c in cuotas if c.pagado_por} | {gerente_id}:
                ficha = uow.cuentas.ficha(cuenta_id)
                nombres[cuenta_id] = (
                    f"{ficha.datos.nombres} {ficha.datos.apellidos}"
                    if ficha
                    else "Cuenta eliminada"
                )
        return ReporteMes(
            hoy,
            ResumenMes.de(mes, cuotas),
            cuotas,
            nombres,
            nombres[gerente_id],
            atrasadas,
            anterior,
        )
