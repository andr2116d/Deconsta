"""El modo prueba, para una demostración: lo activa y lo apaga solo el gerente, lo ve todo el
espacio y, mientras está activo, no se comprueba a nombre de quién están las cuentas (del
proveedor ni del gerente) y se aceptan documentos y vouchers inventados, revisando monto y
fecha."""

from decimal import Decimal

import pytest
from fastapi.testclient import TestClient

from app.acceso.dominio.modelos import Rol
from app.deudas.dominio.modelos import LugarPago
from app.yape.dominio.modelos import Envio, Paso, TitularBilletera
from tests.conftest import Equipo, FabricaCliente
from tests.dobles import imagen
from tests.test_bcp import BcpFalso, transferir
from tests.test_categorias import sesion
from tests.test_documentos import LEIDO, dobles
from tests.test_documentos import subir as subir_documento
from tests.test_pagos import comprobante, voucher
from tests.test_registro_simple import SIN_FOTO
from tests.test_tarjeta_verificada import TARJETA
from tests.test_yape import (
    CLAVE,
    DEUDA,
    GERENTE_ID,
    CelularBcpFalso,
    CuentasFalsas,
    Destinos,
    SipFalso,
    armar,
    cuenta_bcp,
)
from tests.test_yape import sesion as sesion_yape

MODO = "/api/v1/reglas/modo-prueba"


@pytest.fixture
def cliente(crear_cliente: FabricaCliente) -> TestClient:
    cliente = crear_cliente(registro_simple=True)
    dobles(cliente).revisor.datos = LEIDO
    return cliente


def test_solo_el_gerente_lo_activa_y_todo_el_espacio_lo_ve(
    cliente: TestClient, equipo: Equipo
) -> None:
    gerente = sesion(cliente, equipo.gerente)
    asistente = sesion(cliente, equipo.asistente)
    assert asistente.get(MODO).json() == {"activo": False, "desde": None}

    prohibido = asistente.put(MODO, json={"activo": True})
    assert prohibido.status_code == 403
    activado = gerente.put(MODO, json={"activo": True})
    assert activado.status_code == 200, activado.json()
    assert activado.json()["activo"] is True

    assert asistente.get(MODO).json()["activo"] is True
    assert gerente.put(MODO, json={"activo": False}).json() == {"activo": False, "desde": None}


def test_en_prueba_se_aceptan_vouchers_inventados_pero_se_revisa_el_monto(
    cliente: TestClient, equipo: Equipo
) -> None:
    sesion(cliente, equipo.gerente).put(MODO, json={"activo": True})
    asistente = sesion(cliente, equipo.asistente)
    deuda = asistente.post(DEUDAS, json=SIN_FOTO).json()["deuda"]

    dobles(cliente).revisor.veredicto_comprobante = "alterado"
    voucher(asistente, importe=Decimal("250.00"), codigo_pago=None)
    inventado = comprobante(asistente, deuda["id"], 501)
    assert inventado["estado"] == "listo", inventado["senales"]
    assert {s["riesgo"] for s in inventado["senales"]} <= {"bajo", "medio"}

    voucher(
        asistente,
        importe=Decimal("10.00"),
        codigo_pago=None,
        numero_operacion="0458400",
        lugar=LugarPago.BILLETERA,
    )
    otro_monto = comprobante(asistente, deuda["id"], 502)
    assert otro_monto["estado"] == "rechazado"
    assert "MONTO_MENOR" in {s["codigo"] for s in otro_monto["senales"]}
    # En prueba un rechazo no cuenta para bloquear el registro de pagos.
    assert otro_monto["registro_bloqueado"] is False


def test_en_prueba_el_documento_dudoso_de_la_asistente_se_registra(
    cliente: TestClient, equipo: Equipo
) -> None:
    asistente = sesion(cliente, equipo.asistente)
    revisor = dobles(cliente).revisor
    revisor.veredicto = "alterado"
    revisor.motivos = ("El total está superpuesto sobre otra cifra",)
    assert subir_documento(asistente, imagen(81))["estado"] == "rechazado"

    sesion(cliente, equipo.gerente).put(MODO, json={"activo": True})

    assert subir_documento(asistente, imagen(82))["estado"] == "listo"


def test_en_prueba_se_transfiere_sin_comprobar_el_titular() -> None:
    bcp = CelularBcpFalso()
    casos = armar(
        destinos=Destinos(billetera=None, cuenta_bcp=True),
        celular_bcp=bcp,
        cuentas=CuentasFalsas(cuenta_bcp(), "654321"),
    )
    casos.yapeos._modo_prueba = lambda _gerente_id: True

    yapeo = casos.yapeos.iniciar(sesion_yape(), DEUDA, 1)
    casos.pendientes.pop()()

    assert (yapeo.paso, yapeo.envio) == (Paso.LISTO, Envio.SI)
    assert bcp.transferencias[0][1] == ()


def test_sin_titulares_el_bcp_transfiere_a_cualquier_cuenta() -> None:
    bcp = BcpFalso(titular="QUISPE MAMANI JUAN")

    transferir(bcp, titulares=())

    assert bcp.enviado


def test_en_prueba_los_medios_del_gerente_se_guardan_sin_verificar() -> None:
    sip = SipFalso({"974772906": TitularBilletera("Nicolas Romero Castillo", ("Yape",))})
    bcp = CelularBcpFalso()
    casos = armar(sip=sip, celular_bcp=bcp, cuentas=CuentasFalsas(cuenta_bcp(), "654321"))
    casos.billeteras.guardadas[GERENTE_ID] = {}
    casos.yapeos._modo_prueba = lambda _gerente_id: True

    casos.yapeos.guardar_billetera(
        sesion_yape(Rol.GERENTE), {"tipo": "yape", "numero": "974772906", "clave": CLAVE}
    )

    assert "yape" in casos.billeteras.guardadas[GERENTE_ID]
    assert sip.consultas == []
    assert casos.yapeos.verificar_tarjeta(GERENTE_ID, TARJETA, "654321") is None
    assert casos.yapeos.verificar_cuenta(GERENTE_ID, cuenta_bcp(), "654321") is False
    assert bcp.verificaciones == [] and bcp.verificaciones_cuenta == []


DEUDAS = "/api/v1/deudas"
