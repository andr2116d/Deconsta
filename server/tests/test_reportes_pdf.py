"""El reporte mensual sin base de datos: sus cifras, el mes que se pide y su PDF."""

import io
from datetime import UTC, date, datetime
from decimal import Decimal
from uuid import uuid4
from zoneinfo import ZoneInfo

import pytest
from pypdf import PdfReader

from app.reportes.aplicacion.reportes import mes_de
from app.reportes.dominio.errores import MesInvalido
from app.reportes.dominio.modelos import (
    CuotaReporte,
    EstadoCuotaReporte,
    ReporteMes,
    ResumenMes,
)
from app.reportes.infraestructura.pdf import nombre_archivo, nombre_mes, pdf_del_reporte

MES = date(2026, 12, 1)
LUCIA = uuid4()


def cuota(concepto: str, importe: str, dia: int, estado: EstadoCuotaReporte) -> CuotaReporte:
    pagada = estado.pagada
    return CuotaReporte(
        deuda_id=uuid4(),
        concepto=concepto,
        categoria="Luz" if "luz" in concepto.lower() else None,
        cuota=1,
        cuotas=1,
        importe=Decimal(importe),
        vence_el=MES.replace(day=dia),
        estado=estado,
        pagado_el=MES.replace(day=dia) if pagada else None,
        pagado_por=LUCIA if pagada else None,
    )


CUOTAS = [
    cuota("Luz de la casa", "182.40", 3, EstadoCuotaReporte.PAGADA),
    cuota("Agua <de> la casa & más", "62.30", 8, EstadoCuotaReporte.POR_VERIFICAR),
    cuota("Internet", "129.00", 5, EstadoCuotaReporte.VENCIDA),
    cuota("Préstamo", "1250.00", 15, EstadoCuotaReporte.PENDIENTE),
]


def reporte(cuotas: list[CuotaReporte]) -> ReporteMes:
    return ReporteMes(
        date(2026, 12, 9), ResumenMes.de(MES, cuotas), cuotas, {LUCIA: "Lucía Vega"}, "Valentina"
    )


def texto(pdf: bytes) -> tuple[int, str]:
    lector = PdfReader(io.BytesIO(pdf))
    return len(lector.pages), " ".join(p.extract_text() for p in lector.pages)


def test_el_resumen_separa_lo_pagado_de_lo_que_falta() -> None:
    resumen = ResumenMes.de(MES, CUOTAS)

    assert (resumen.total, resumen.pagado, resumen.por_pagar, resumen.vencido) == (
        Decimal("1623.70"),
        Decimal("244.70"),
        Decimal("1379.00"),
        Decimal("129.00"),
    )
    assert (resumen.cuotas, resumen.cuotas_pagadas) == (4, 2)
    assert ResumenMes.de(MES, []).total == Decimal("0")


@pytest.mark.parametrize("texto_mes", ["2026-13", "2026-1", "diciembre", "1999-12", "2028-01"])
def test_el_mes_se_escribe_aaaa_mm_y_dentro_del_rango(texto_mes: str) -> None:
    with pytest.raises(MesInvalido):
        mes_de(texto_mes, date(2026, 12, 9))
    assert mes_de("2027-12", date(2026, 12, 9)) == date(2027, 12, 1)


def test_el_pdf_trae_las_cifras_y_cada_cuota() -> None:
    contenido = pdf_del_reporte(
        reporte(CUOTAS), datetime(2026, 12, 9, 15, tzinfo=UTC), ZoneInfo("America/Lima")
    )

    paginas, leido = texto(contenido)
    assert contenido.startswith(b"%PDF")
    assert paginas == 1
    for esperado in (
        "Diciembre 2026",
        "Espacio de Valentina",
        "Generado el 9 de diciembre de 2026, 10:00",
        "S/ 1,623.70",
        "Agua <de> la casa & más",
        "Por verificar",
        "Vencida",
        "Lucía Vega",
        "Página 1 de 1",
    ):
        assert esperado in leido, esperado
    assert nombre_archivo(MES) == "deconsta-reporte-2026-12.pdf"
    assert nombre_mes(MES) == "diciembre 2026"


def test_un_mes_largo_repite_la_cabecera_y_numera_las_paginas() -> None:
    contenido = pdf_del_reporte(reporte(CUOTAS * 8), datetime.now(UTC), ZoneInfo("America/Lima"))
    paginas, leido = texto(contenido)
    assert paginas == 2
    assert "Página 2 de 2" in leido and "Total del mes" in leido


def test_un_mes_sin_cuotas_lo_dice() -> None:
    _, leido = texto(pdf_del_reporte(reporte([]), datetime.now(UTC), ZoneInfo("America/Lima")))
    assert "No hay cuotas registradas que venzan en diciembre 2026." in leido
