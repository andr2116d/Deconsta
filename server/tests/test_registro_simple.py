"""El registro simple de deudas (REGISTRO_SIMPLE): la foto es opcional, se pide lo mínimo
(concepto, importe, vencimiento, proveedor y categoría) y nada espera autorización del gerente, ni
por el titular ni por el límite. Un documento alterado o repetido se sigue rechazando. La deuda de
un proveedor elegido de la lista la paga la asistente desde el celular."""

from dataclasses import replace
from decimal import Decimal

import pytest
from fastapi.testclient import TestClient

from tests.conftest import Equipo, FabricaCliente
from tests.dobles import imagen
from tests.test_categorias import sesion
from tests.test_deudas import DEUDAS, VENCE, notificaciones, registrar
from tests.test_documentos import LEIDO, dobles, subir
from tests.test_pagos import comprobante, pagar, voucher
from tests.test_proveedores import DATOS, PROVEEDORES, Cuenta
from tests.test_yape import CLAVE, CelularFalso
from tests.test_yape_api import YAPEOS, configurar

SIN_FOTO = {
    "concepto": "Útiles de oficina",
    "cuotas": [{"vence_el": VENCE, "importe": "250.00"}],
}


@pytest.fixture
def cliente(crear_cliente: FabricaCliente) -> TestClient:
    cliente = crear_cliente(registro_simple=True)
    dobles(cliente).revisor.datos = LEIDO
    # Nunca el celular real: la verificación de billeteras se prueba aparte.
    cliente.app.state.contenedor.yapeos._verificador = None  # type: ignore[attr-defined]
    return cliente


def proveedor(cliente: TestClient, equipo: Equipo) -> str:
    """Hidrandina, con su Yape, registrada por el gerente."""
    gerente = Cuenta(sesion(cliente, equipo.gerente), equipo.gerente.id)
    creado = gerente.abrir(gerente.enviar(PROVEEDORES, DATOS, "proveedor"), "proveedor")
    return str(creado["id"])


def test_sin_foto_se_registra_lo_minimo_y_queda_lista_para_pagar(
    cliente: TestClient, equipo: Equipo
) -> None:
    asistente = sesion(cliente, equipo.asistente)

    respuesta = asistente.post(DEUDAS, json=SIN_FOTO)

    assert respuesta.status_code == 201, respuesta.json()
    deuda = respuesta.json()["deuda"]
    assert (deuda["documento_id"], deuda["estado"], deuda["motivos"]) == (
        None,
        "registrada",
        [],
    )
    assert (deuda["lugares_pago"], deuda["revision_pendiente"]) == ([], False)
    assert deuda["id"] in [d["id"] for d in asistente.get(DEUDAS).json()]
    por_pagar = asistente.get("/api/v1/pagos/por-pagar").json()["cuotas"]
    assert [c["deuda_id"] for c in por_pagar] == [deuda["id"]]
    gerente = sesion(cliente, equipo.gerente)
    assert notificaciones(gerente)[0]["tipo"] == "DEUDA_REGISTRADA"


def test_nada_espera_autorizacion_ni_por_el_limite_ni_por_el_titular(
    cliente: TestClient, equipo: Equipo
) -> None:
    gerente = sesion(cliente, equipo.gerente)
    gerente.post("/api/v1/reglas/limite", json={"limite_importe": "100.00"})
    asistente = sesion(cliente, equipo.asistente)
    documento = subir(asistente, imagen(71))

    con_foto = registrar(
        asistente, documento["id"], titular_nombre="Otra Persona", lugares_pago=[]
    ).json()["deuda"]
    sin_foto = asistente.post(DEUDAS, json=SIN_FOTO).json()["deuda"]

    for deuda in (con_foto, sin_foto):
        assert (deuda["estado"], deuda["motivos"]) == ("registrada", [])
    gerente = sesion(cliente, equipo.gerente)
    assert gerente.get(DEUDAS, params={"pendientes": True}).json() == []


def test_un_documento_ya_usado_se_sigue_rechazando(cliente: TestClient, equipo: Equipo) -> None:
    asistente = sesion(cliente, equipo.asistente)
    documento = subir(asistente, imagen(72))
    assert registrar(asistente, documento["id"]).status_code == 201

    otra_vez = registrar(asistente, documento["id"])

    assert (otra_vez.status_code, otra_vez.json()["code"]) == (409, "DOCUMENTO_YA_USADO")


def test_las_opciones_del_registro_traen_los_proveedores_activos(
    cliente: TestClient, equipo: Equipo
) -> None:
    proveedor_id = proveedor(cliente, equipo)
    asistente = sesion(cliente, equipo.asistente)

    opciones = asistente.get(f"{DEUDAS}/registro").json()

    assert opciones["simple"] is True
    assert opciones["proveedores"] == [
        {"id": proveedor_id, "nombre": "Hidrandina", "mora_diaria": None}
    ]


def test_el_proveedor_debe_ser_uno_activo_del_espacio(cliente: TestClient, equipo: Equipo) -> None:
    asistente = sesion(cliente, equipo.asistente)

    respuesta = asistente.post(
        DEUDAS, json={**SIN_FOTO, "proveedor_id": "00000000-0000-4000-8000-000000000000"}
    )

    assert (respuesta.status_code, set(respuesta.json()["fields"])) == (422, {"proveedor_id"})


def test_la_asistente_registra_sin_foto_la_deuda_de_un_proveedor_y_la_paga_en_el_acto(
    cliente: TestClient, equipo: Equipo
) -> None:
    proveedor_id = proveedor(cliente, equipo)
    yapeos = cliente.app.state.contenedor.yapeos  # type: ignore[attr-defined]
    celular = CelularFalso(imagen=imagen(900))
    yapeos._celular = celular
    yapeos._lanzar = lambda tarea: tarea()
    gerente = Cuenta(sesion(cliente, equipo.gerente), equipo.gerente.id)
    gerente.abrir(configurar(gerente, CLAVE), "billetera")
    asistente = Cuenta(sesion(cliente, equipo.asistente), equipo.asistente.id)
    opciones = asistente.cliente.get(f"{DEUDAS}/registro").json()
    assert opciones["pago_celular"] is True

    deuda = asistente.cliente.post(
        DEUDAS,
        json={
            **SIN_FOTO,
            "cuotas": [{"vence_el": VENCE, "importe": "182.40"}],
            "proveedor_id": proveedor_id,
        },
    ).json()["deuda"]
    assert deuda["proveedor_id"] == proveedor_id
    # Sin documento, el destino sale del proveedor elegido.
    destino = asistente.cliente.get(f"/api/v1/yape/destinos/{deuda['id']}").json()
    assert (destino["proveedor"], destino["importe"]) == ("Hidrandina", "182.40")
    # El gerente solo registra: pagar es de la asistente.
    del_gerente = gerente.cliente.post(YAPEOS, json={"deuda_id": deuda["id"], "cuota": 1})
    assert (del_gerente.status_code, del_gerente.json()["code"]) == (403, "SIN_PERMISO")
    voucher(asistente.cliente)
    yapeo = asistente.cliente.post(YAPEOS, json={"deuda_id": deuda["id"], "cuota": 1})
    assert yapeo.status_code == 202, yapeo.json()
    pago = asistente.cliente.post(f"{YAPEOS}/{yapeo.json()['id']}/pago")

    assert pago.status_code == 201, pago.json()
    assert pago.json()["estado"] == "confirmado"
    assert celular.claves == [CLAVE]


def test_con_el_registro_completo_el_documento_sigue_siendo_obligatorio(
    crear_cliente: FabricaCliente, equipo: Equipo
) -> None:
    completo = crear_cliente(registro_simple=False)
    asistente = sesion(completo, equipo.asistente)

    respuesta = asistente.post(DEUDAS, json={**SIN_FOTO, "lugares_pago": ["agente"]})

    assert (respuesta.status_code, set(respuesta.json()["fields"])) == (422, {"documento_id"})
    assert asistente.get(f"{DEUDAS}/registro").json()["simple"] is False


def test_sin_registro_simple_elegir_otro_proveedor_no_salta_la_autorizacion(
    crear_cliente: FabricaCliente, equipo: Equipo
) -> None:
    completo = crear_cliente(registro_simple=False)
    dobles(completo).revisor.datos = LEIDO
    gerente = Cuenta(sesion(completo, equipo.gerente), equipo.gerente.id)
    hidrandina = gerente.abrir(gerente.enviar(PROVEEDORES, DATOS, "proveedor"), "proveedor")
    otro = gerente.abrir(
        gerente.enviar(
            PROVEEDORES,
            {"razon_social": "Librería Central S.A.C.", "ruc": "20100047218"},
            "proveedor",
        ),
        "proveedor",
    )
    asistente = sesion(completo, equipo.asistente)

    def con(proveedor_id: str, semilla: int) -> dict:
        documento = subir(asistente, imagen(semilla))
        # Bajar el importe a mano haría esperar al gerente.
        respuesta = registrar(
            asistente,
            documento["id"],
            cuotas=[{"vence_el": VENCE, "importe": "100.00"}],
            proveedor_id=proveedor_id,
        )
        assert respuesta.status_code == 201, respuesta.json()
        return respuesta.json()["deuda"]

    # El proveedor del documento (su RUC es el leído) no espera al gerente; otro, sí.
    assert con(str(hidrandina["id"]), 91)["estado"] == "registrada"
    # Otro recibo (otro periodo): el mismo documento no respalda dos deudas.
    dobles(completo).revisor.datos = replace(LEIDO, periodo="2026-10")
    ajeno = con(str(otro["id"]), 92)
    assert (ajeno["estado"], ajeno["motivos"]) == ("por_autorizar", ["DATOS_CORREGIDOS"])

    # Si luego se enciende el registro simple, el gerente sigue viendo lo que espera.
    simple = crear_cliente(registro_simple=True)
    opciones = sesion(simple, equipo.gerente).get(f"{DEUDAS}/registro").json()
    assert opciones["por_autorizar"] == 1


def test_el_pago_de_la_asistente_no_espera_al_gerente(cliente: TestClient, equipo: Equipo) -> None:
    asistente = sesion(cliente, equipo.asistente)
    deuda = asistente.post(DEUDAS, json=SIN_FOTO).json()["deuda"]
    voucher(asistente, importe=Decimal("250.00"), codigo_pago=None)
    subido = comprobante(asistente, deuda["id"], 621)

    pago = pagar(asistente, deuda["id"], subido["id"])

    assert pago.status_code == 201, pago.json()
    assert pago.json()["estado"] == "confirmado"
    gerente = sesion(cliente, equipo.gerente)
    assert "PAGO_POR_VERIFICAR" not in {n["tipo"] for n in notificaciones(gerente)}
