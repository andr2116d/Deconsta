"""El modo prueba, para una demostración: lo activa y lo apaga solo el gerente, lo ve todo el
espacio y, mientras está activo, no se comprueba a nombre de quién están las cuentas (del
proveedor ni del gerente) y se aceptan documentos y vouchers inventados, revisando monto y
fecha."""

from decimal import Decimal

import pytest
from fastapi.testclient import TestClient

from app.acceso.dominio.modelos import Rol
from app.deudas.dominio.modelos import LugarPago
from app.yape.dominio.errores import YapeSinConfigurar
from app.yape.dominio.modelos import Envio, Paso, TitularBilletera
from app.yape.infraestructura.bcp import CelularBcp
from tests.conftest import Equipo, FabricaCliente
from tests.dobles import imagen
from tests.test_bcp import CLAVE as CLAVE_BCP
from tests.test_bcp import CUENTA as CUENTA_BCP
from tests.test_bcp import BcpFalso, Tiempo, transferir
from tests.test_categorias import sesion
from tests.test_documentos import LEIDO, dobles
from tests.test_documentos import subir as subir_documento
from tests.test_pagos import comprobante, pagar, voucher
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


def test_en_prueba_con_solo_la_tarjeta_se_transfiere_con_la_clave_del_servicio() -> None:
    bcp = CelularBcpFalso()
    casos = armar(
        destinos=Destinos(billetera=None, cuenta_bcp=True),
        celular_bcp=bcp,
        cuentas=CuentasFalsas(tarjeta_=True),
    )
    casos.billeteras.guardadas[GERENTE_ID] = {}
    assert not casos.yapeos.configurado(sesion_yape(), "bcp")

    casos.yapeos._modo_prueba = lambda _gerente_id: True
    casos.yapeos.iniciar(sesion_yape(), DEUDA, 1)
    casos.pendientes.pop()()

    # Sin origen ni claves: el BCP propone la cuenta y el servicio pone su clave.
    assert bcp.origenes == [""]
    assert bcp.transferencias[0][2:] == ("", "")


def test_en_prueba_con_solo_la_tarjeta_se_yapea_con_la_clave_del_servicio() -> None:
    casos = armar(cuentas=CuentasFalsas(tarjeta_=True))
    casos.billeteras.guardadas[GERENTE_ID] = {}
    with pytest.raises(YapeSinConfigurar):
        casos.yapeos.iniciar(sesion_yape(), DEUDA, 1)

    casos.yapeos._modo_prueba = lambda _gerente_id: True
    yapeo = casos.yapeos.iniciar(sesion_yape(), DEUDA, 1)
    casos.pendientes.pop()()

    assert yapeo.envio is Envio.SI
    assert casos.celular.claves == [""]


@pytest.mark.parametrize(("importe", "medio"), [("50.00", "bcp"), ("10.00", "yape")])
def test_con_cuenta_y_billetera_mas_de_diez_soles_van_por_transferencia(
    importe: str, medio: str
) -> None:
    casos = armar(
        destinos=Destinos(billetera="yape", cuenta_bcp=True, importe=Decimal(importe)),
        celular_bcp=CelularBcpFalso(),
        cuentas=CuentasFalsas(cuenta_bcp(), "654321"),
    )

    assert casos.yapeos.destino(sesion_yape(), DEUDA, None).billetera == medio


def test_el_bcp_sin_origen_ni_clave_usa_la_clave_del_servicio() -> None:
    bcp = BcpFalso(origen="19100000000123")
    tiempo = Tiempo()
    celular = CelularBcp(
        ejecutor=bcp, pausa=tiempo.pausa, reloj=tiempo.reloj, pin_respaldo=CLAVE_BCP
    )

    celular.transferir(CUENTA_BCP, Decimal("1.00"), (), "", "", "", lambda _paso: None)

    assert bcp.enviado
    assert bcp.clave == CLAVE_BCP


def test_en_prueba_cualquier_foto_paga_la_cuota_completa(
    cliente: TestClient, equipo: Equipo
) -> None:
    sesion(cliente, equipo.gerente).put(MODO, json={"activo": True})
    asistente = sesion(cliente, equipo.asistente)
    primera = asistente.post(DEUDAS, json=SIN_FOTO).json()["deuda"]
    segunda = asistente.post(DEUDAS, json={**SIN_FOTO, "concepto": "Tóner de la impresora"}).json()[
        "deuda"
    ]

    # Una foto que no se puede leer, y la misma foto para las dos deudas.
    dobles(cliente).lector.texto = "~~ ::"
    pagos = []
    for deuda in (primera, segunda):
        subido = comprobante(asistente, deuda["id"], 601)
        assert subido["estado"] in {"ilegible", "listo", "rechazado"}, subido
        respuesta = pagar(asistente, deuda["id"], subido["id"])
        assert respuesta.status_code == 201, respuesta.json()
        pagos.append(respuesta.json())

    assert [(p["estado"], p["importe"]) for p in pagos] == [("confirmado", "250.00")] * 2
    assert asistente.get("/api/v1/pagos/por-pagar").json()["cuotas"] == []
