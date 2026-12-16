"""Reglas del análisis de un comprobante de pago.

Se reutilizan las capas del análisis de documentos (lectura, revisión con IA y metadatos) y lo
leído se compara con la cuota que dice pagar. A la IA no se le dice qué se espera: lee el
comprobante a ciegas y la comparación la hace el dominio.

- Ilegible: no se lee el texto, el importe o la fecha. Se sube una foto mejor; no cuenta para el
  bloqueo del registro de pagos.
- Rechazado (riesgo alto): no es un comprobante, otra moneda, fecha futura o anterior al registro
  de la deuda, otro código de pago, un importe que no es el de la cuota o señales de alteración.
  Cuenta para el bloqueo, salvo la posible mora: una deuda vencida pagada con más.
- Con riesgo medio el comprobante sirve, pero baja la confianza que ve el gerente: otra empresa,
  otro titular, un lugar que no se marcó en la deuda, sin número de operación, datos que no
  aparecen en el texto leído.

En un agente, un voucher por menos que la cuota vale si los demás vouchers del mismo día completan
la cuota: eso se comprueba al registrar el pago.
"""

import re
import unicodedata
from collections.abc import Iterable
from dataclasses import dataclass, replace
from datetime import date
from decimal import Decimal

from app.deudas.dominio.modelos import LugarPago
from app.deudas.dominio.mora import MoraDelDia, formatear_tasa, mora_al, moras_aceptables
from app.documentos.dominio.analisis import (
    CONFIANZA_MINIMA,
    MINIMO_CARACTERES,
    importes_en_texto,
    normalizar_numero,
)
from app.documentos.dominio.modelos import Capa, Lectura, Riesgo, Senal
from app.pagos.dominio.modelos import (
    AnalisisComprobante,
    DatosComprobante,
    EstadoComprobante,
    Moneda,
)
from app.reglas.dominio.importes import formatear_soles

DATOS_A_MANO = "DATOS_A_MANO"

# Lo que impide revisar el comprobante: se pide una foto mejor.
ILEGIBLES = frozenset({"COMPROBANTE_ILEGIBLE", "SIN_IMPORTE", "SIN_FECHA"})
# Con riesgo alto, pero no es un intento de pasar un comprobante que no corresponde.
NO_CUENTAN = frozenset({"POSIBLE_MORA"})
# La prueba de una mora en modo prueba: inventada se acepta, pero se revisan el monto y la fecha.
CONSERVAR_EN_PRUEBA = ILEGIBLES | frozenset(
    {
        "MONTO_MENOR",
        "MONTO_MAYOR",
        "POSIBLE_MORA",
        "FECHA_FUTURA",
        "FECHA_ANTERIOR_A_LA_DEUDA",
        "OTRA_MONEDA",
        "COMPROBANTE_REPETIDO",
    }
)
# Palabras que no distinguen a una empresa: «Hidrandina S.A.» y «HIDRANDINA» son la misma.
PALABRAS_SOCIETARIAS = frozenset(
    {"sa", "saa", "sac", "srl", "eirl", "sociedad", "anonima", "abierta", "cerrada", "empresa",
     "de", "del", "la", "las", "los", "y", "peru", "servicios", "distribucion", "electrica"}
)  # fmt: skip
MINIMO_CODIGO_PARCIAL = 6
# Comprobantes que no corresponden en 24 horas antes de bloquear el registro de pagos.
MAXIMO_RECHAZADOS = 3
# Vouchers de un mismo pago: un agente lo cobra por partes.
MAXIMO_COMPROBANTES = 5


@dataclass(frozen=True)
class CuotaEsperada:
    """Lo que debería decir el comprobante: la cuota y la deuda que dice pagar."""

    importe: Decimal
    codigo_pago: str | None
    # La empresa que emitió el documento de la deuda, si se leyó.
    empresa: str | None
    titular: str | None
    lugares: tuple[LugarPago, ...]
    # El día en que se registró la deuda, en la zona del espacio.
    registrada_el: date
    vencida: bool
    # La mora aprobada de la cuota: el pago puede incluirla.
    mora: Decimal | None = None
    # La mora diaria pactada y el vencimiento de la cuota: el voucher puede traer la mora que se
    # debía el día en que se pagó; lo que falte queda pendiente.
    mora_diaria: Decimal | None = None
    vence_el: date | None = None
    # Se completa la mora que quedó pendiente al pagar la cuota: `importe` es esa mora.
    saldo_mora: bool = False

    def mora_debida(self, pagado_el: date | None) -> MoraDelDia:
        """La mora diaria que se debía el día del pago; sin mora pactada, cero."""
        if self.vence_el is None or pagado_el is None or self.saldo_mora:
            return MoraDelDia(0, Decimal("0"))
        return mora_al(self.importe, self.mora_diaria, self.vence_el, pagado_el)

    def mora_completa(self, pagado: Decimal, pagado_el: date | None) -> bool:
        """Lo pagado de más es la mora diaria de ese día, contando un día más o uno menos."""
        if not self.mora_diaria or self.vence_el is None or pagado_el is None:
            return False
        extra = pagado - self.importe
        return extra > 0 and extra in moras_aceptables(
            self.importe, self.mora_diaria, self.vence_el, pagado_el
        )


def _senal(capa: Capa, codigo: str, detalle: str, riesgo: Riesgo) -> Senal:
    return Senal(capa, codigo, detalle, riesgo)


# En modo prueba el voucher de un pago solo se revisa por su monto.
MONTO_EN_PRUEBA = frozenset(
    {
        "COMPROBANTE_ILEGIBLE",
        "SIN_IMPORTE",
        "OTRA_MONEDA",
        "MONTO_MENOR",
        "MONTO_MAYOR",
        "POSIBLE_MORA",
        "MORA_PENDIENTE",
        "MORA_PARCIAL",
        "PAGO_PARCIAL",
    }
)


def evaluar_en_prueba(
    datos: DatosComprobante, lectura: Lectura, esperada: CuotaEsperada, hoy: date
) -> list[Senal]:
    """El voucher en modo prueba: solo su monto frente a lo que se debe hoy (la cuota con la mora
    de hoy). No se revisan la fecha, la empresa, el código, el titular, su autenticidad ni si se
    repite. Por menos que la cuota no se rechaza: otros vouchers pueden completarla."""
    supuesto = replace(datos, es_comprobante=True, pagado_el=hoy)
    senales = []
    for senal in evaluar(supuesto, lectura, esperada, hoy):
        if senal.codigo not in MONTO_EN_PRUEBA:
            continue
        if senal.codigo == "MONTO_MENOR" and datos.importe is not None:
            senal = _senal(
                Capa.IA,
                "PAGO_PARCIAL",
                f"Este voucher paga {formatear_soles(datos.importe)} y la cuota es "
                f"{formatear_soles(esperada.importe)}. Si se pagó por partes, sube los otros "
                "vouchers: juntos deben sumar la cuota.",
                Riesgo.BAJO,
            )
        senales.append(senal)
    return senales


def senal_modo_prueba() -> Senal:
    """En modo prueba el voucher no se lee ni se revisa: cualquier foto paga la cuota."""
    return _senal(
        Capa.LECTURA,
        "MODO_PRUEBA",
        "El voucher se recibió y queda listo para registrar el pago.",
        Riesgo.BAJO,
    )


def senal_ilegible() -> Senal:
    return _senal(
        Capa.LECTURA,
        "COMPROBANTE_ILEGIBLE",
        "No pudimos leer el comprobante. Sube una foto nítida, completa y con buena luz, o la "
        "captura original de la operación.",
        Riesgo.ALTO,
    )


def senal_legibilidad(lectura: Lectura) -> Senal | None:
    caracteres = sum(c.isalnum() for c in lectura.texto)
    if caracteres >= MINIMO_CARACTERES and lectura.confianza >= CONFIANZA_MINIMA:
        return None
    return senal_ilegible()


def _alfanumerico(valor: str) -> str:
    return re.sub(r"[^0-9A-Z]", "", valor.upper())


def _palabras(nombre: str) -> set[str]:
    plano = "".join(
        c for c in unicodedata.normalize("NFKD", nombre.casefold()) if not unicodedata.combining(c)
    )
    return {p for p in re.findall(r"[a-z0-9]+", plano) if len(p) >= 3} - PALABRAS_SOCIETARIAS


def mismo_nombre(uno: str, otro: str) -> bool:
    """Comparten alguna palabra que distingue: «Pluz Energía Perú» y «PLUZ ENERGIA»."""
    return bool(_palabras(uno) & _palabras(otro))


def mismo_codigo(leido: str, esperado: str) -> bool:
    """Iguales, o uno contiene al otro si el más corto tiene al menos seis caracteres: un voucher
    puede mostrar «54871236-0» para el suministro 54871236."""
    a, b = normalizar_numero(leido), normalizar_numero(esperado)
    if a == b:
        return True
    corto, largo = sorted((a, b), key=len)
    return len(corto) >= MINIMO_CODIGO_PARCIAL and corto in largo


def _importe(senales: list[Senal], datos: DatosComprobante, esperada: CuotaEsperada) -> None:
    """Vale la cuota y, con una mora aprobada, también la cuota con la mora: la empresa pudo no
    cobrarla al final. Con mora diaria, vale la cuota con la mora que se debía el día del pago y,
    si trae menos mora, la diferencia queda pendiente."""
    importe = datos.importe
    assert importe is not None
    debida = esperada.mora_debida(datos.pagado_el)
    extra = esperada.mora or debida.importe
    objetivo = esperada.importe + extra
    if importe in (esperada.importe, objetivo) or esperada.mora_completa(importe, datos.pagado_el):
        if debida.cobra and importe == esperada.importe:
            senales.append(_senal_mora_pendiente(importe, esperada, debida))
        return
    if debida.cobra and esperada.importe < importe < objetivo:
        senales.append(_senal_mora_pendiente(importe, esperada, debida))
        return
    if esperada.saldo_mora and 0 < importe < objetivo:
        # La mora pendiente se puede completar por partes: lo que falte sigue pendiente.
        senales.append(
            _senal(
                Capa.IA,
                "MORA_PARCIAL",
                f"Este voucher paga {formatear_soles(importe)} de los "
                f"{formatear_soles(objetivo)} de mora pendiente: el resto seguirá pendiente.",
                Riesgo.BAJO,
            )
        )
        return
    pagado, total = formatear_soles(importe), formatear_soles(objetivo)
    con_mora = (
        " con la mora aprobada"
        if esperada.mora
        else f" con {debida.dias} {'día' if debida.dias == 1 else 'días'} de mora"
        if debida.cobra
        else ""
    )
    que = "la mora pendiente" if esperada.saldo_mora else "la cuota"
    if importe < objetivo:
        if datos.lugar is LugarPago.AGENTE:
            senales.append(
                _senal(
                    Capa.IA,
                    "PAGO_PARCIAL",
                    f"Este voucher paga {pagado} de {total}{con_mora}. Si el agente te lo cobró "
                    "por partes, sube los otros vouchers del mismo día: juntos deben sumarlo.",
                    Riesgo.BAJO,
                )
            )
            return
        senales.append(
            _senal(
                Capa.IA,
                "MONTO_MENOR",
                f"El voucher paga {pagado} y {que} es {total}{con_mora}. Sube el comprobante "
                f"del pago completo de {'esa mora' if esperada.saldo_mora else 'esta cuota'}.",
                Riesgo.ALTO,
            )
        )
        return
    diferencia = formatear_soles(importe - objetivo)
    if esperada.vencida and not extra and not esperada.mora_diaria:
        senales.append(
            _senal(
                Capa.IA,
                "POSIBLE_MORA",
                f"El voucher paga {pagado}, {diferencia} más que la cuota. Como la deuda está "
                "vencida, puede ser mora: declárala con este voucher como prueba y, cuando tu "
                "gerente la apruebe, registra el pago.",
                Riesgo.ALTO,
            )
        )
        return
    senales.append(
        _senal(
            Capa.IA,
            "MONTO_MAYOR",
            f"El voucher paga {pagado} y {que} es {total}{con_mora}. Si incluye una comisión, "
            "debe figurar aparte en el voucher.",
            Riesgo.ALTO,
        )
    )


def _senal_mora_pendiente(importe: Decimal, esperada: CuotaEsperada, debida: MoraDelDia) -> Senal:
    """Se pagó la cuota con menos mora de la que se debía ese día: no se rechaza, la diferencia
    queda pendiente."""
    assert esperada.mora_diaria is not None
    total = esperada.importe + debida.importe
    dias = f"{debida.dias} {'día' if debida.dias == 1 else 'días'}"
    tasa = formatear_tasa(esperada.mora_diaria)
    pagado, falta = formatear_soles(importe), formatear_soles(total - importe)
    return _senal(
        Capa.IA,
        "MORA_PENDIENTE",
        f"Se pagó {dias} después del vencimiento: con la mora de {tasa} diario se debían "
        f"{formatear_soles(total)}. El voucher paga {pagado}: faltan {falta} de mora, que "
        "quedan pendientes.",
        Riesgo.BAJO,
    )


def _codigo(
    senales: list[Senal], datos: DatosComprobante, lectura: Lectura, esperada: CuotaEsperada
) -> None:
    esperado = esperada.codigo_pago
    if not esperado:
        return
    # Si el texto leído trae el código de la deuda, la IA lo leyó mal o no lo vio: vale.
    if _alfanumerico(esperado) in _alfanumerico(lectura.texto):
        return
    if not datos.codigo_pago:
        senales.append(
            _senal(
                Capa.IA,
                "SIN_CODIGO",
                "El voucher no muestra el código de pago o suministro: no pudimos confirmar que "
                "sea de esta deuda.",
                Riesgo.MEDIO,
            )
        )
    elif not mismo_codigo(datos.codigo_pago, esperado):
        senales.append(
            _senal(
                Capa.IA,
                "CODIGO_DISTINTO",
                "El voucher paga otro código de pago o suministro, no el de esta deuda.",
                Riesgo.ALTO,
            )
        )


def _fecha(senales: list[Senal], pagado_el: date, hoy: date, esperada: CuotaEsperada) -> None:
    if pagado_el > hoy:
        senales.append(
            _senal(
                Capa.IA,
                "FECHA_FUTURA",
                "La fecha del pago es posterior a hoy. Revisa que sea el comprobante correcto.",
                Riesgo.ALTO,
            )
        )
    elif pagado_el < esperada.registrada_el:
        senales.append(
            _senal(
                Capa.IA,
                "FECHA_ANTERIOR_A_LA_DEUDA",
                "El pago es de antes de que se registrara la deuda: no puede ser su pago. Sube el "
                "comprobante del pago que hiciste para esta deuda.",
                Riesgo.ALTO,
            )
        )


def _contraste(
    senales: list[Senal], datos: DatosComprobante, lectura: Lectura, esperada: CuotaEsperada
) -> None:
    """Lo que no impide el pago, pero baja la confianza que ve el gerente."""
    if datos.importe is not None and datos.importe not in importes_en_texto(lectura.texto):
        senales.append(
            _senal(
                Capa.IA,
                "IMPORTE_NO_CONFIRMADO",
                "El importe que leímos no aparece tal cual en el texto del comprobante.",
                Riesgo.MEDIO,
            )
        )
    operacion = _alfanumerico(datos.numero_operacion or "")
    if not operacion:
        senales.append(
            _senal(
                Capa.IA,
                "SIN_OPERACION",
                "El comprobante no muestra un número de operación: no se puede rastrear el pago.",
                Riesgo.MEDIO,
            )
        )
    elif operacion not in _alfanumerico(lectura.texto):
        senales.append(
            _senal(
                Capa.IA,
                "OPERACION_NO_CONFIRMADA",
                "El número de operación que leímos no aparece en el texto del comprobante.",
                Riesgo.MEDIO,
            )
        )
    # Sin lugares marcados (registro simple), cualquier lugar sirve.
    if datos.lugar and esperada.lugares and datos.lugar not in esperada.lugares:
        senales.append(
            _senal(
                Capa.IA,
                "LUGAR_NO_ACEPTADO",
                "Se pagó en un lugar que no se marcó para esta deuda.",
                Riesgo.MEDIO,
            )
        )
    if datos.empresa and esperada.empresa and not mismo_nombre(datos.empresa, esperada.empresa):
        senales.append(
            _senal(
                Capa.IA,
                "EMPRESA_DISTINTA",
                "La empresa a la que se pagó no parece la que emitió el documento de la deuda.",
                Riesgo.MEDIO,
            )
        )
    if datos.titular and esperada.titular and not mismo_nombre(datos.titular, esperada.titular):
        senales.append(
            _senal(
                Capa.IA,
                "TITULAR_DISTINTO",
                "El titular del voucher no coincide con el de la deuda.",
                Riesgo.MEDIO,
            )
        )
    if datos.comision:
        senales.append(
            _senal(
                Capa.IA,
                "CON_COMISION",
                f"El voucher cobra una comisión de {formatear_soles(datos.comision)} aparte del "
                "servicio.",
                Riesgo.BAJO,
            )
        )


def evaluar(
    datos: DatosComprobante, lectura: Lectura, esperada: CuotaEsperada, hoy: date
) -> list[Senal]:
    """Lo leído del comprobante frente a la cuota que dice pagar."""
    if not datos.es_comprobante:
        return [
            _senal(
                Capa.IA,
                "NO_ES_COMPROBANTE",
                "Este archivo no es el comprobante de un pago (parece el recibo o un documento "
                "por pagar). Sube el voucher o la captura de la operación.",
                Riesgo.ALTO,
            )
        ]
    if datos.moneda in (Moneda.DOLARES, Moneda.OTRA):
        return [
            _senal(
                Capa.IA,
                "OTRA_MONEDA",
                "El pago no está en soles. Deconsta registra solo pagos en soles (PEN).",
                Riesgo.ALTO,
            )
        ]
    senales: list[Senal] = []
    if datos.importe is None:
        senales.append(
            _senal(
                Capa.IA,
                "SIN_IMPORTE",
                "No pudimos leer cuánto se pagó. Sube una foto en la que se vea el importe.",
                Riesgo.ALTO,
            )
        )
    else:
        _importe(senales, datos, esperada)
    if datos.pagado_el is None:
        senales.append(
            _senal(
                Capa.IA,
                "SIN_FECHA",
                "No pudimos leer la fecha del pago. Sube una foto en la que se vea la fecha.",
                Riesgo.ALTO,
            )
        )
    else:
        _fecha(senales, datos.pagado_el, hoy, esperada)
    _codigo(senales, datos, lectura, esperada)
    _contraste(senales, datos, lectura, esperada)
    return senales


def evaluar_prueba_mora(
    datos: DatosComprobante, lectura: Lectura, esperada: CuotaEsperada, hoy: date
) -> list[Senal]:
    """La prueba de una mora: un documento de la empresa o un voucher por más que la cuota, del
    mismo código de pago. La mora declarada se compara al declararla."""
    if not datos.es_comprobante:
        return [
            _senal(
                Capa.IA,
                "NO_ES_PRUEBA",
                "Este archivo no muestra la deuda con mora ni su pago. Sube el documento de la "
                "empresa con el monto con mora, o el voucher que la pagó.",
                Riesgo.ALTO,
            )
        ]
    if datos.moneda in (Moneda.DOLARES, Moneda.OTRA):
        return [
            _senal(
                Capa.IA,
                "OTRA_MONEDA",
                "El monto no está en soles. Deconsta registra solo pagos en soles (PEN).",
                Riesgo.ALTO,
            )
        ]
    senales: list[Senal] = []
    total = datos.total or datos.importe
    if total is None:
        senales.append(
            _senal(
                Capa.IA,
                "SIN_IMPORTE",
                "No pudimos leer el monto con la mora. Sube una foto en la que se vea el total.",
                Riesgo.ALTO,
            )
        )
    elif total <= esperada.importe:
        senales.append(
            _senal(
                Capa.IA,
                "SIN_MORA",
                f"La prueba muestra {formatear_soles(total)}, no más que la cuota de "
                f"{formatear_soles(esperada.importe)}: no prueba una mora.",
                Riesgo.ALTO,
            )
        )
    if datos.pagado_el and datos.pagado_el > hoy:
        senales.append(
            _senal(
                Capa.IA,
                "FECHA_FUTURA",
                "La fecha de la prueba es posterior a hoy. Revisa que sea el documento correcto.",
                Riesgo.ALTO,
            )
        )
    _codigo(senales, datos, lectura, esperada)
    if total is not None and total not in importes_en_texto(lectura.texto):
        senales.append(
            _senal(
                Capa.IA,
                "IMPORTE_NO_CONFIRMADO",
                "El monto que leímos no aparece tal cual en el texto de la prueba.",
                Riesgo.MEDIO,
            )
        )
    if datos.empresa and esperada.empresa and not mismo_nombre(datos.empresa, esperada.empresa):
        senales.append(
            _senal(
                Capa.IA,
                "EMPRESA_DISTINTA",
                "La empresa de la prueba no parece la que emitió el documento de la deuda.",
                Riesgo.MEDIO,
            )
        )
    return senales


def mora_de_la_prueba(datos: DatosComprobante, cuota: Decimal) -> Decimal | None:
    """La mora que muestra la prueba: la que figura aparte o, si no, lo que excede a la cuota."""
    if datos.mora:
        return datos.mora
    total = datos.total or datos.importe
    return total - cuota if total and total > cuota else None


def comparar_mora(datos: DatosComprobante, cuota: Decimal, declarada: Decimal) -> Senal | None:
    mora = mora_de_la_prueba(datos, cuota)
    if mora == declarada:
        return None
    leida = formatear_soles(mora) if mora else "otra"
    return _senal(
        Capa.IA,
        "MORA_NO_COINCIDE",
        f"La mora declarada ({formatear_soles(declarada)}) no coincide con la de la prueba "
        f"({leida}).",
        Riesgo.MEDIO,
    )


def senal_datos_a_mano() -> Senal:
    """La lectura automática falló y quien pagó escribió los datos del voucher."""
    return _senal(
        Capa.LECTURA,
        DATOS_A_MANO,
        "Los datos los escribió quien subió el voucher porque no se pudieron leer solos. Míralo "
        "antes de confirmar el pago.",
        Riesgo.MEDIO,
    )


def senal_repetido() -> Senal:
    return _senal(
        Capa.LECTURA,
        "COMPROBANTE_REPETIDO",
        "Este comprobante ya respalda otro pago del espacio. Sube el de este pago.",
        Riesgo.ALTO,
    )


def estado_tras_analisis(analisis: AnalisisComprobante) -> EstadoComprobante:
    """Lo que no corresponde pesa más que lo ilegible: tapar el importe de una captura alterada
    no la convierte en una foto borrosa."""
    if cuenta_para_bloqueo(analisis.senales):
        return EstadoComprobante.RECHAZADO
    if {s.codigo for s in analisis.senales} & ILEGIBLES:
        return EstadoComprobante.ILEGIBLE
    if analisis.riesgo is Riesgo.ALTO:
        return EstadoComprobante.RECHAZADO
    return EstadoComprobante.LISTO


def cuenta_para_bloqueo(senales: Iterable[Senal]) -> bool:
    """Un comprobante rechazado porque no corresponde. Ni lo ilegible ni la posible mora
    cuentan."""
    return any(s.riesgo is Riesgo.ALTO and s.codigo not in NO_CUENTAN | ILEGIBLES for s in senales)
