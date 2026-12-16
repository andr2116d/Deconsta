"""La mora diaria pactada de una deuda.

Como en un banco: la empresa cobra un porcentaje del importe de la cuota por cada día de atraso,
desde el día siguiente al vencimiento y sin interés sobre interés. Una cuota de S/ 100 con 1 %
diario, pagada 3 días tarde, cuesta S/ 103.

La mora se calcula para un día: el de hoy, para saber cuánto pagar, o el del voucher, para saber
cuánto se debía cuando se pagó. Lo que no se pagó de la mora al pagar la cuota queda pendiente.
"""

import re
from dataclasses import dataclass
from datetime import date, timedelta
from decimal import ROUND_HALF_UP, Decimal, InvalidOperation

TASA_MINIMA = Decimal("0.01")
TASA_MAXIMA = Decimal("10")
CENTIMO = Decimal("0.01")
# La empresa puede contar un día más o uno menos (el día del pago, el del vencimiento): un voucher
# con la mora de un día de diferencia se toma como la mora completa.
TOLERANCIA_DIAS = 1


@dataclass(frozen=True)
class MoraDelDia:
    dias: int
    importe: Decimal

    @property
    def cobra(self) -> bool:
        return self.importe > 0


def mora_al(importe: Decimal, tasa: Decimal | None, vence_el: date, dia: date) -> MoraDelDia:
    """La mora de una cuota al día dado. Sin tasa, o si aún no vence, no hay mora."""
    dias = max(0, (dia - vence_el).days)
    if not tasa or not dias:
        return MoraDelDia(dias if tasa else 0, Decimal("0"))
    mora = (importe * tasa / 100 * dias).quantize(CENTIMO, rounding=ROUND_HALF_UP)
    return MoraDelDia(dias, mora)


def moras_aceptables(importe: Decimal, tasa: Decimal, vence_el: date, dia: date) -> set[Decimal]:
    """La mora completa al día dado, contando un día más o uno menos."""
    dias = max(0, (dia - vence_el).days)
    return {
        mora_al(importe, tasa, vence_el, vence_el + timedelta(days=d)).importe
        for d in range(max(0, dias - TOLERANCIA_DIAS), dias + TOLERANCIA_DIAS + 1)
        if d > 0
    }


def error_tasa(valor: str | None) -> str | None:
    """El porcentaje diario: de 0.01 a 10, con hasta dos decimales. Vacío: sin mora."""
    texto = (valor or "").strip().replace(",", ".").rstrip("%").strip()
    if not texto:
        return None
    # Solo dígitos y un punto: «1e30» o «Infinity» no son un porcentaje.
    if not re.fullmatch(r"\d{1,3}(\.\d+)?", texto):
        return "Escribe el porcentaje diario con números, por ejemplo 1 o 0.5."
    try:
        tasa = Decimal(texto)
    except InvalidOperation:
        return "Escribe el porcentaje diario con números, por ejemplo 1 o 0.5."
    if not tasa.is_finite() or tasa != tasa.quantize(CENTIMO, rounding=ROUND_HALF_UP):
        return "Usa como máximo dos decimales, por ejemplo 0.25."
    if not TASA_MINIMA <= tasa <= TASA_MAXIMA:
        return f"La mora diaria va de {TASA_MINIMA} % a {TASA_MAXIMA:.0f} %."
    return None


def a_tasa(valor: str | None) -> Decimal | None:
    """El porcentaje ya validado con error_tasa; None si viene vacío."""
    texto = (valor or "").strip().replace(",", ".").rstrip("%").strip()
    return Decimal(texto).quantize(CENTIMO) if texto else None


def formatear_tasa(tasa: Decimal) -> str:
    """«1 %», «0.5 %»: sin ceros que sobran."""
    texto = f"{tasa.normalize():f}"
    return f"{texto} %"
