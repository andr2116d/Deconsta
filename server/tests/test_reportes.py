from dataclasses import replace
from datetime import date, timedelta

import pytest
from fastapi.testclient import TestClient

from app.core.fechas import sumar_meses
from tests.conftest import Equipo
from tests.test_categorias import sesion
from tests.test_documentos import LEIDO, dobles
from tests.test_historial import otra, pagada
from tests.test_pagos import PAGOS, deuda_de, hoy
from tests.test_proveedores import DATOS, HIDRANDINA, PROVEEDORES, Cuenta

REPORTES = "/api/v1/reportes/mensual"


@pytest.fixture
def gerente(cliente: TestClient, equipo: Equipo) -> TestClient:
    dobles(cliente).revisor.datos = LEIDO
    return sesion(cliente, equipo.gerente)


@pytest.fixture
def asistente(cliente: TestClient, equipo: Equipo, gerente: TestClient) -> TestClient:
    return sesion(cliente, equipo.asistente)


def cuota(dia: date, importe: str) -> list[dict]:
    return [{"vence_el": dia.isoformat(), "importe": importe}]


def mes_actual() -> str:
    return f"{hoy():%Y-%m}"


def test_la_serie_trae_los_doce_meses_con_lo_pagado_y_lo_que_falta(
    asistente: TestClient, gerente: TestClient
) -> None:
    pagada(asistente, gerente, 31)
    otra(gerente, 32, "2026-08", concepto="Agua de la casa", cuotas=cuota(hoy(), "50.00"))

    respuesta = gerente.get(REPORTES)

    assert respuesta.status_code == 200, respuesta.json()
    meses = respuesta.json()["meses"]
    assert [m["mes"] for m in meses] == [f"{sumar_meses(hoy(), i):%Y-%m}" for i in range(-11, 1)]
    actual = meses[-1]
    assert (actual["total"], actual["pagado"], actual["por_pagar"], actual["vencido"]) == (
        "232.40",
        "182.40",
        "50.00",
        "0.00",
    )
    assert (actual["cuotas"], actual["cuotas_pagadas"]) == (2, 1)
    assert all(m["total"] == "0.00" and m["cuotas"] == 0 for m in meses[:-1])


def test_el_detalle_del_mes_dice_el_estado_de_cada_cuota_y_quien_pago(
    asistente: TestClient, gerente: TestClient
) -> None:
    deuda = pagada(asistente, gerente, 41)
    otra(gerente, 42, "2026-09", concepto="Agua de la casa", cuotas=cuota(hoy(), "50.00"))
    anterior = hoy().replace(day=1) - timedelta(days=1)
    otra(gerente, 43, "2026-10", concepto="Internet", cuotas=cuota(anterior, "99.00"))

    def estados(mes: str) -> dict[str, tuple[str, str | None]]:
        respuesta = gerente.get(f"{REPORTES}/{mes}")
        assert respuesta.status_code == 200, respuesta.json()
        return {c["concepto"]: (c["estado"], c["pagado_por"]) for c in respuesta.json()["cuotas"]}

    assert estados(mes_actual()) == {
        "Luz de la casa": ("por_verificar", "Lucía Vega"),
        "Agua de la casa": ("pendiente", None),
    }
    assert estados(f"{anterior:%Y-%m}") == {"Internet": ("vencida", None)}
    gerente.post(f"{PAGOS}/{deuda['pago']['id']}/confirmacion")
    assert estados(mes_actual())["Luz de la casa"] == ("pagada", "Lucía Vega")
    resumen = gerente.get(f"{REPORTES}/{anterior:%Y-%m}").json()["resumen"]
    assert (resumen["vencido"], resumen["por_pagar"]) == ("99.00", "99.00")


def test_el_mes_reparte_lo_pagado_y_lo_que_falta_entre_quienes_cobran(
    asistente: TestClient, gerente: TestClient, equipo: Equipo
) -> None:
    pagada(asistente, gerente, 51)
    otra(gerente, 52, "2026-09", concepto="Luz del local", cuotas=cuota(hoy(), "40.00"))
    dobles(gerente).revisor.datos = replace(LEIDO, emisor="SEDAPAL  S.A.", emisor_ruc=None)
    deuda_de(gerente, 53, concepto="Agua de la casa", cuotas=cuota(hoy(), "50.00"))
    dobles(gerente).revisor.datos = replace(LEIDO, emisor=None, emisor_ruc=None, periodo="2026-10")
    deuda_de(gerente, 54, concepto="Cuota del club", cuotas=cuota(hoy(), "30.00"))

    def entidades() -> list[tuple[str | None, bool, str, str, str]]:
        respuesta = gerente.get(f"{REPORTES}/{mes_actual()}")
        assert respuesta.status_code == 200, respuesta.json()
        reporte = respuesta.json()
        claves = {c["concepto"]: c["entidad"] for c in reporte["cuotas"]}
        assert claves == {
            "Luz de la casa": f"ruc:{HIDRANDINA}",
            "Luz del local": f"ruc:{HIDRANDINA}",
            "Agua de la casa": "nombre:a s sedapal",
            "Cuota del club": None,
        }
        return [
            (e["nombre"], e["proveedor"], e["total"], e["pagado"], e["por_pagar"])
            for e in reporte["entidades"]
        ]

    # Del que suma más al que suma menos, y lo que no dice quién cobra, al final.
    assert entidades() == [
        ("Hidrandina S.A.", False, "222.40", "182.40", "40.00"),
        ("SEDAPAL S.A.", False, "50.00", "0.00", "50.00"),
        (None, False, "30.00", "0.00", "30.00"),
    ]
    # Registrado como proveedor, lleva su nombre.
    cuenta = Cuenta(gerente, equipo.gerente.id)
    cuenta.abrir(cuenta.enviar(PROVEEDORES, DATOS, "proveedor"), "proveedor")
    assert entidades()[0] == ("Hidrandina", True, "222.40", "182.40", "40.00")


def test_el_reporte_es_solo_del_gerente_y_valida_el_mes(
    asistente: TestClient, gerente: TestClient
) -> None:
    for ruta in (REPORTES, f"{REPORTES}/{mes_actual()}", f"{REPORTES}/{mes_actual()}/pdf"):
        respuesta = asistente.get(ruta)
        assert (respuesta.status_code, respuesta.json()["code"]) == (403, "SIN_PERMISO")
    lejano = f"{sumar_meses(hoy(), 14):%Y-%m}"
    for mes in ("2026-13", "diciembre", "1999-12", lejano):
        respuesta = gerente.get(f"{REPORTES}/{mes}")
        assert (respuesta.status_code, respuesta.json()["code"]) == (422, "DATOS_INVALIDOS")


def test_el_pdf_del_mes_se_descarga_con_su_nombre(
    asistente: TestClient, gerente: TestClient
) -> None:
    pagada(asistente, gerente, 51)
    vacio = f"{sumar_meses(hoy(), -5):%Y-%m}"

    for mes in (mes_actual(), vacio):
        respuesta = gerente.get(f"{REPORTES}/{mes}/pdf")
        assert respuesta.status_code == 200
        assert respuesta.headers["content-type"] == "application/pdf"
        assert f'filename="deconsta-reporte-{mes}.pdf"' in respuesta.headers["content-disposition"]
        assert respuesta.content.startswith(b"%PDF")
