"""Por defecto se ve lo que falta pagar del mes en curso y lo atrasado; lo pagado, no."""

from datetime import date, timedelta

import pytest
from fastapi.testclient import TestClient

from app.core.fechas import fin_de_mes
from tests.conftest import Equipo
from tests.test_categorias import sesion
from tests.test_documentos import LEIDO, dobles
from tests.test_historial import HISTORIAL, otra, pagada
from tests.test_pagos import PAGOS, hoy
from tests.test_panel import PANEL

CALENDARIO = "/api/v1/deudas/calendario"


@pytest.fixture
def gerente(cliente: TestClient, equipo: Equipo) -> TestClient:
    dobles(cliente).revisor.datos = LEIDO
    return sesion(cliente, equipo.gerente)


@pytest.fixture
def asistente(cliente: TestClient, equipo: Equipo, gerente: TestClient) -> TestClient:
    return sesion(cliente, equipo.asistente)


def cuota(dia: date, importe: str) -> list[dict]:
    return [{"vence_el": dia.isoformat(), "importe": importe}]


def test_por_pagar_y_el_panel_muestran_el_mes_en_curso_y_lo_atrasado(gerente: TestClient) -> None:
    primero = hoy().replace(day=1)
    atrasada = cuota(primero - timedelta(10), "50.00")
    otra(gerente, 11, "2026-01", concepto="Agua atrasada", cuotas=atrasada)
    otra(gerente, 12, "2026-02", concepto="Luz del mes", cuotas=cuota(fin_de_mes(hoy()), "80.00"))
    siguiente = fin_de_mes(hoy()) + timedelta(days=3)
    otra(gerente, 13, "2026-03", concepto="Internet siguiente", cuotas=cuota(siguiente, "99.00"))

    por_pagar = gerente.get(f"{PAGOS}/por-pagar").json()["cuotas"]
    resumen = gerente.get(PANEL).json()["resumen"]

    # Lo del mes siguiente aparece cuando llegue su mes.
    assert [c["concepto"] for c in por_pagar] == ["Agua atrasada", "Luz del mes"]
    assert (resumen["por_pagar"], resumen["cuotas_por_pagar"], resumen["vencidas"]) == (
        "130.00",
        2,
        1,
    )
    assert [p["concepto"] for p in resumen["cuotas"]] == ["Agua atrasada", "Luz del mes"]


def test_el_calendario_no_muestra_lo_ya_pagado_y_el_historial_si(
    asistente: TestClient, gerente: TestClient
) -> None:
    deuda = pagada(asistente, gerente, 21)
    gerente.post(f"{PAGOS}/{deuda['pago']['id']}/confirmacion")
    otra(gerente, 22, "2026-07", concepto="Agua de la casa")
    desde = hoy().replace(day=1)

    calendario = gerente.get(
        CALENDARIO, params={"desde": desde.isoformat(), "hasta": fin_de_mes(desde).isoformat()}
    ).json()
    historial = gerente.get(HISTORIAL).json()["deudas"]

    assert [v["concepto"] for v in calendario["vencimientos"]] == ["Agua de la casa"]
    # El historial también muestra lo ya pagado, para abrir su comprobante.
    assert sorted(d["concepto"] for d in historial) == ["Agua de la casa", "Luz de la casa"]
