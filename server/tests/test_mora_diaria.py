"""La mora diaria pactada: un porcentaje de la cuota por cada día de atraso, como en un banco. Se
pone al registrar la deuda (el proveedor la propone), la jornada dice cuánto suma hoy, el voucher
se compara con lo que se debía el día del pago y la mora que faltó queda pendiente hasta que otro
voucher la complete."""

from datetime import date, timedelta
from decimal import Decimal

import pytest
from fastapi.testclient import TestClient

from app.deudas.dominio.mora import error_tasa, formatear_tasa, mora_al, moras_aceptables
from tests.conftest import Equipo, FabricaCliente
from tests.dobles import imagen
from tests.test_categorias import sesion
from tests.test_deudas import DEUDAS, notificaciones
from tests.test_documentos import LEIDO, dobles
from tests.test_pagos import PAGOS, comprobante, hoy, omitiendo, pagar, voucher
from tests.test_proveedores import DATOS, PROVEEDORES, Cuenta
from tests.test_registro_simple import SIN_FOTO
from tests.test_yape import CLAVE, CelularFalso
from tests.test_yape_api import YAPEOS, configurar

PANEL = "/api/v1/panel"


@pytest.fixture
def cliente(crear_cliente: FabricaCliente) -> TestClient:
    cliente = crear_cliente(registro_simple=True)
    dobles(cliente).revisor.datos = LEIDO
    cliente.app.state.contenedor.yapeos._verificador = None  # type: ignore[attr-defined]
    return cliente


def vencida(cliente: TestClient, dias: int, mora: str | None = "1", **extra: object) -> dict:
    """Una deuda sin foto de S/ 100 que venció hace `dias` días."""
    vence = (hoy() - timedelta(days=dias)).isoformat()
    respuesta = cliente.post(
        DEUDAS,
        json={
            **SIN_FOTO,
            "cuotas": [{"vence_el": vence, "importe": "100.00"}],
            "mora_diaria": mora,
            **extra,
        },
    )
    assert respuesta.status_code == 201, respuesta.json()
    return respuesta.json()["deuda"]


def test_la_mora_se_cuenta_por_dia_desde_el_vencimiento_sin_interes_sobre_interes() -> None:
    vence = date(2026, 12, 1)
    tasa = Decimal("1")
    assert mora_al(Decimal("100"), tasa, vence, vence).importe == 0
    assert mora_al(Decimal("100"), tasa, vence, date(2026, 12, 4)).importe == Decimal("3.00")
    assert mora_al(Decimal("182.40"), Decimal("0.5"), vence, date(2026, 12, 3)).importe == (
        Decimal("1.82")
    )
    assert mora_al(Decimal("100"), None, vence, date(2026, 12, 9)).importe == 0
    # Un día más o uno menos también es la mora completa.
    assert moras_aceptables(Decimal("100"), tasa, vence, date(2026, 12, 4)) == {
        Decimal("2.00"),
        Decimal("3.00"),
        Decimal("4.00"),
    }
    assert error_tasa("") is None
    assert error_tasa("1,5") is None
    assert error_tasa("0") is not None
    assert error_tasa("12") is not None
    assert error_tasa("0.125") is not None
    assert error_tasa("uno") is not None
    assert formatear_tasa(Decimal("1.00")) == "1 %"
    assert formatear_tasa(Decimal("0.50")) == "0.5 %"


def test_la_deuda_guarda_su_mora_y_la_jornada_suma_la_de_hoy(
    cliente: TestClient, equipo: Equipo
) -> None:
    asistente = sesion(cliente, equipo.asistente)

    deuda = vencida(asistente, 3)

    assert (deuda["mora_diaria"], deuda["mora_hoy"], deuda["mora_dias"]) == ("1.00", "3.00", 3)
    [cuota] = asistente.get(PANEL).json()["jornada"]["cuotas"]
    assert (cuota["mora_diaria"], cuota["mora"], cuota["mora_dias"], cuota["total"]) == (
        "1.00",
        "3.00",
        3,
        "103.00",
    )
    assert cuota["de_proveedor"] is False
    gerente = sesion(cliente, equipo.gerente)
    [del_resumen] = gerente.get(PANEL).json()["resumen"]["cuotas"]
    assert del_resumen["total"] == "103.00"
    [por_pagar] = asistente.get(f"{PAGOS}/por-pagar").json()["cuotas"]
    assert (por_pagar["mora_diaria"], por_pagar["mora_hoy"], por_pagar["mora_dias"]) == (
        "1.00",
        "3.00",
        3,
    )
    sin_mora = vencida(asistente, 3, mora=None)
    assert (sin_mora["mora_diaria"], sin_mora["mora_hoy"]) == (None, "0")


def test_la_mora_diaria_tiene_limites(cliente: TestClient, equipo: Equipo) -> None:
    asistente = sesion(cliente, equipo.asistente)

    respuesta = asistente.post(DEUDAS, json={**SIN_FOTO, "mora_diaria": "15"})

    assert (respuesta.status_code, set(respuesta.json()["fields"])) == (422, {"mora_diaria"})


def test_el_voucher_con_la_mora_del_dia_paga_la_cuota_completa(
    cliente: TestClient, equipo: Equipo
) -> None:
    asistente = sesion(cliente, equipo.asistente)
    deuda = vencida(asistente, 3)

    voucher(asistente, importe=Decimal("103.00"), codigo_pago=None)
    leido = comprobante(asistente, deuda["id"], 401)
    pago = pagar(asistente, deuda["id"], leido["id"])

    assert leido["estado"] == "listo", leido["senales"]
    assert pago.status_code == 201, pago.json()
    assert (pago.json()["importe"], pago.json()["mora"], pago.json()["mora_pendiente"]) == (
        "103.00",
        "3.00",
        "0",
    )


def test_sin_la_mora_el_pago_vale_y_la_mora_queda_pendiente_hasta_completarla(
    cliente: TestClient, equipo: Equipo
) -> None:
    asistente = sesion(cliente, equipo.asistente)
    deuda = vencida(asistente, 3)

    voucher(asistente, importe=Decimal("100.00"), codigo_pago=None)
    leido = comprobante(asistente, deuda["id"], 402)
    assert leido["estado"] == "listo"
    assert [s["codigo"] for s in leido["senales"]] == ["MORA_PENDIENTE"]
    pago = pagar(asistente, deuda["id"], leido["id"]).json()
    assert (pago["importe"], pago["mora"], pago["mora_pendiente"]) == ("100.00", "0", "3.00")

    jornada = asistente.get(PANEL).json()["jornada"]
    assert jornada["cuotas"] == []
    [pendiente] = jornada["moras_pendientes"]
    assert (pendiente["pago_id"], pendiente["pendiente"]) == (pago["id"], "3.00")
    detalle = asistente.get(f"{DEUDAS}/{deuda['id']}").json()
    assert detalle["cuotas"][0]["mora_pendiente"] == "3.00"

    # Un voucher por más de la mora pendiente no corresponde.
    voucher(asistente, importe=Decimal("5.00"), codigo_pago=None, numero_operacion="0458300")
    de_mas = comprobante(asistente, deuda["id"], 403)
    assert "MONTO_MAYOR" in {s["codigo"] for s in de_mas["senales"]}

    voucher(asistente, importe=Decimal("3.00"), codigo_pago=None, numero_operacion="0458301")
    resto = comprobante(asistente, deuda["id"], 404)
    assert resto["estado"] == "listo", resto["senales"]
    completo = asistente.post(f"{PAGOS}/{pago['id']}/mora", json={"comprobantes": [resto["id"]]})
    assert completo.status_code == 200, completo.json()
    assert (completo.json()["importe"], completo.json()["mora"]) == ("103.00", "3.00")
    assert completo.json()["mora_pendiente"] == "0.00"
    assert asistente.get(PANEL).json()["jornada"]["moras_pendientes"] == []
    otra_vez = asistente.post(f"{PAGOS}/{pago['id']}/mora", json={"comprobantes": [resto["id"]]})
    assert (otra_vez.status_code, otra_vez.json()["code"]) == (409, "SIN_MORA_PENDIENTE")

    gerente = sesion(cliente, equipo.gerente)
    # La cuota cuenta en el mes en que venció.
    mes = (hoy() - timedelta(days=3)).strftime("%Y-%m")
    reporte = gerente.get(f"/api/v1/reportes/mensual/{mes}").json()
    assert (reporte["resumen"]["mora"], reporte["resumen"]["mora_pendiente"]) == ("3.00", "0.00")
    assert reporte["cuotas"][0]["mora"] == "3.00"
    assert gerente.get(f"/api/v1/reportes/mensual/{mes}/pdf").status_code == 200


def test_el_reporte_detalla_la_mora_de_cada_cuota_y_de_cada_entidad(
    cliente: TestClient, equipo: Equipo
) -> None:
    asistente = sesion(cliente, equipo.asistente)
    # Las tres vencieron el mismo día: hoy van 4 días de atraso.
    sin_pagar = vencida(asistente, 4)
    pagada = vencida(asistente, 4, concepto="Agua de la oficina")
    sin_tasa = vencida(asistente, 4, mora=None, concepto="Teléfono fijo")
    voucher(asistente, importe=Decimal("100.00"), codigo_pago=None)
    leido = comprobante(asistente, pagada["id"], 411)
    assert pagar(asistente, pagada["id"], leido["id"]).status_code == 201

    gerente = sesion(cliente, equipo.gerente)
    mes = (hoy() - timedelta(days=4)).strftime("%Y-%m")
    reporte = gerente.get(f"/api/v1/reportes/mensual/{mes}").json()
    cuotas = {c["deuda_id"]: c for c in reporte["cuotas"]}

    campos = (
        "importe",
        "mora_diaria",
        "mora_hoy",
        "mora",
        "mora_pendiente",
        "dias_atraso",
        "total",
    )
    assert [cuotas[d["id"]][k] for k in campos for d in [sin_pagar]] == [
        "100.00",
        "1.00",
        "4.00",
        "0.00",
        "0.00",
        4,
        "104.00",
    ]
    # Pagada el mismo día sin la mora: quedan pendientes los 4 días.
    assert [cuotas[pagada["id"]][k] for k in campos] == [
        "100.00",
        "1.00",
        "0.00",
        "0.00",
        "4.00",
        4,
        "100.00",
    ]
    assert [cuotas[sin_tasa["id"]][k] for k in campos] == [
        "100.00",
        None,
        "0.00",
        "0.00",
        "0.00",
        4,
        "100.00",
    ]
    resumen = reporte["resumen"]
    assert (resumen["mora"], resumen["mora_pendiente"], resumen["mora_hoy"]) == (
        "0.00",
        "4.00",
        "4.00",
    )
    assert sum(Decimal(e["mora_hoy"]) for e in reporte["entidades"]) == Decimal("4.00")
    assert sum(Decimal(e["mora_pendiente"]) for e in reporte["entidades"]) == Decimal("4.00")
    assert gerente.get(f"/api/v1/reportes/mensual/{mes}/pdf").status_code == 200


def test_el_proveedor_propone_su_mora_y_el_boton_paga_la_cuota_con_la_de_hoy(
    cliente: TestClient, equipo: Equipo
) -> None:
    gerente = Cuenta(sesion(cliente, equipo.gerente), equipo.gerente.id)
    creado = gerente.abrir(
        gerente.enviar(PROVEEDORES, {**DATOS, "mora_diaria": "0.5"}, "proveedor"), "proveedor"
    )
    assert creado["mora_diaria"] == "0.50"
    asistente = Cuenta(sesion(cliente, equipo.asistente), equipo.asistente.id)
    [opcion] = asistente.cliente.get(f"{DEUDAS}/registro").json()["proveedores"]
    assert opcion["mora_diaria"] == "0.50"

    deuda = vencida(asistente.cliente, 4, mora=opcion["mora_diaria"], proveedor_id=creado["id"])
    [cuota] = asistente.cliente.get(PANEL).json()["jornada"]["cuotas"]
    assert (cuota["de_proveedor"], cuota["total"]) == (True, "102.00")

    yapeos = cliente.app.state.contenedor.yapeos  # type: ignore[attr-defined]
    yapeos._celular = CelularFalso(imagen=imagen(901))
    yapeos._lanzar = lambda tarea: tarea()
    gerente.abrir(configurar(gerente, CLAVE), "billetera")
    destino = asistente.cliente.get(f"/api/v1/yape/destinos/{deuda['id']}").json()
    assert destino["importe"] == "102.00"
    voucher(asistente.cliente, importe=Decimal("102.00"), codigo_pago=None)
    yapeo = asistente.cliente.post(YAPEOS, json={"deuda_id": deuda["id"], "cuota": 1})
    assert yapeo.status_code == 202, yapeo.json()
    pago = asistente.cliente.post(f"{YAPEOS}/{yapeo.json()['id']}/pago")
    assert pago.status_code == 201, pago.json()
    assert (pago.json()["importe"], pago.json()["mora"]) == ("102.00", "2.00")


def test_la_mora_de_un_dia_menos_cuenta_como_completa(cliente: TestClient, equipo: Equipo) -> None:
    asistente = sesion(cliente, equipo.asistente)
    deuda = vencida(asistente, 3)

    voucher(asistente, importe=Decimal("102.00"), codigo_pago=None)
    leido = comprobante(asistente, deuda["id"], 411)
    pago = pagar(asistente, deuda["id"], leido["id"]).json()

    assert (pago["mora"], pago["mora_pendiente"]) == ("2.00", "0")


def test_la_mora_pendiente_se_completa_por_partes_y_se_avisa_al_gerente(
    cliente: TestClient, equipo: Equipo
) -> None:
    asistente = sesion(cliente, equipo.asistente)
    deuda = vencida(asistente, 5)
    voucher(asistente, importe=Decimal("100.00"), codigo_pago=None)
    pago = pagar(asistente, deuda["id"], comprobante(asistente, deuda["id"], 412)["id"]).json()
    assert pago["mora_pendiente"] == "5.00"

    voucher(asistente, importe=Decimal("2.00"), codigo_pago=None, numero_operacion="0458500")
    parte = comprobante(asistente, deuda["id"], 413)
    assert parte["estado"] == "listo", parte["senales"]
    assert [s["codigo"] for s in parte["senales"]] == ["MORA_PARCIAL"]
    completo = asistente.post(f"{PAGOS}/{pago['id']}/mora", json={"comprobantes": [parte["id"]]})

    assert completo.json()["mora_pendiente"] == "3.00"
    gerente = sesion(cliente, equipo.gerente)
    assert "MORA_COMPLETADA" in {n["tipo"] for n in notificaciones(gerente)}


def test_sin_verificar_la_parte_de_la_mora_pagada_no_se_pierde(
    cliente: TestClient, equipo: Equipo
) -> None:
    gerente = sesion(cliente, equipo.gerente)
    deuda = vencida(gerente, 5)
    voucher(gerente, importe=Decimal("103.00"), codigo_pago=None)
    leido = comprobante(gerente, deuda["id"], 414)

    pago = omitiendo(gerente, deuda["id"], leido["id"]).json()

    assert (pago["importe"], pago["mora"], pago["mora_pendiente"]) == ("103.00", "3.00", "2.00")


def test_la_mora_pendiente_de_una_deuda_anulada_ya_no_se_muestra(
    cliente: TestClient, equipo: Equipo
) -> None:
    gerente = sesion(cliente, equipo.gerente)
    # La cuota 1 se paga sin su mora; la 2 sigue por pagar, así que la deuda aún se anula.
    deuda = vencida(
        gerente,
        2,
        cuotas=[
            {"vence_el": (hoy() - timedelta(days=2)).isoformat(), "importe": "100.00"},
            {"vence_el": (hoy() + timedelta(days=28)).isoformat(), "importe": "100.00"},
        ],
    )
    voucher(gerente, importe=Decimal("100.00"), codigo_pago=None)
    pagar(gerente, deuda["id"], comprobante(gerente, deuda["id"], 415)["id"])
    assert gerente.get(PANEL).json()["resumen"]["moras_pendientes"]

    anulada = gerente.post(f"{DEUDAS}/{deuda['id']}/anulacion", json={"motivo": "Era otra"})

    assert anulada.status_code == 200, anulada.json()
    assert gerente.get(PANEL).json()["resumen"]["moras_pendientes"] == []


def test_una_mora_escrita_con_notacion_rara_no_rompe(cliente: TestClient, equipo: Equipo) -> None:
    asistente = sesion(cliente, equipo.asistente)

    for valor in ("1e30", "Infinity", "NaN"):
        assert error_tasa(valor) is not None
        respuesta = asistente.post(DEUDAS, json={**SIN_FOTO, "mora_diaria": valor})
        assert (respuesta.status_code, set(respuesta.json()["fields"])) == (422, {"mora_diaria"})
