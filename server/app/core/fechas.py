"""Fechas de calendario compartidas por los módulos: meses en la zona del espacio."""

import calendar
from datetime import date


def fin_de_mes(dia: date) -> date:
    """El último día del mes de `dia`."""
    return dia.replace(day=calendar.monthrange(dia.year, dia.month)[1])


def sumar_meses(dia: date, meses: int) -> date:
    """El primer día del mes que queda `meses` después (o antes, si es negativo) del de `dia`."""
    indice = dia.year * 12 + dia.month - 1 + meses
    return date(indice // 12, indice % 12 + 1, 1)
