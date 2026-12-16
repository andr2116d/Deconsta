"""Pagar con Yape por la API, contra Postgres: el gerente configura su clave en un sobre y nada
más; la asistente yapea a un proveedor registrado con Yape y su pago queda confirmado. Solo el
celular es falso."""

from typing import Any

import pytest
from fastapi.testclient import TestClient

from tests.conftest import Equipo, consultar
from tests.dobles import imagen
from tests.test_categorias import sesion
from tests.test_deudas import notificaciones
from tests.test_pagos import PAGOS, deuda_de, voucher
from tests.test_proveedores import DATOS, PROVEEDORES, Cuenta
from tests.test_yape import CLAVE, CelularBcpFalso, CelularFalso

BILLETERAS = "/api/v1/cuenta/billeteras"
CUENTA_BANCARIA = "/api/v1/cuenta/cuenta-bancaria"
YAPEOS = "/api/v1/yape/yapeos"


@pytest.fixture
def celular(cliente: TestClient) -> CelularFalso:
    """Yape habilitado con un celular falso; el yapeo corre en el acto, sin hilo."""
    yapeos = cliente.app.state.contenedor.yapeos  # type: ignore[attr-defined]
    falso = CelularFalso(imagen=imagen(900))
    yapeos._celular = falso
    yapeos._lanzar = lambda tarea: tarea()
    return falso


@pytest.fixture
def gerente(cliente: TestClient, equipo: Equipo) -> Cuenta:
    from tests.test_documentos import LEIDO, dobles

    dobles(cliente).revisor.datos = LEIDO
    # Nunca el celular real, aunque el .env de esta PC habilite Pagar con Yape: la verificación
    # en Sip se prueba con dobles en test_yape y test_sip.
    cliente.app.state.contenedor.yapeos._verificador = None  # type: ignore[attr-defined]
    return Cuenta(sesion(cliente, equipo.gerente), equipo.gerente.id)


def configurar(gerente: Cuenta, clave: str, numero: str = "974772906") -> Any:
    """Registra su Yape con la clave."""
    return gerente.enviar(
        BILLETERAS, {"tipo": "yape", "numero": numero, "clave": clave}, "billetera"
    )


def test_el_gerente_registra_sus_billeteras_cifradas_y_la_clave_nunca_sale(
    gerente: Cuenta, cliente: TestClient, equipo: Equipo, base: str, celular: CelularFalso
) -> None:
    vacia = gerente.abrir(gerente.pedir("GET", BILLETERAS), "billetera")
    assert vacia == {"billeteras": [], "habilitado": True}

    gerente.abrir(configurar(gerente, CLAVE), "billetera")
    guardadas = gerente.abrir(
        gerente.enviar(
            BILLETERAS,
            {"tipo": "plin", "numero": "912 345 678", "clave": "Plin2026"},
            "billetera",
        ),
        "billetera",
    )

    assert [(b["tipo"], b["numero"], b["con_clave"]) for b in guardadas["billeteras"]] == [
        ("yape", "974772906", True),
        ("plin", "912345678", True),
    ]
    assert "clave" not in str(guardadas).replace("con_clave", "")
    filas = consultar(base, "SELECT numero_cifrado, clave_cifrada FROM billetera_pago")
    assert all(CLAVE.encode() not in bytes(c) and b"Plin2026" not in bytes(c) for _, c in filas)
    assert all(b"974772906" not in bytes(n) for n, _ in filas)
    acciones = consultar(
        base, "SELECT accion FROM auditoria WHERE accion LIKE 'BILLETERA_%' ORDER BY id"
    )
    assert [a for (a,) in acciones] == ["BILLETERA_REGISTRADA", "BILLETERA_REGISTRADA"]
    invalida = configurar(gerente, "12ab56")
    assert (invalida.status_code, invalida.json()["code"]) == (422, "DATOS_INVALIDOS")
    assert set(invalida.json()["fields"]) == {"clave"}

    quitar = gerente.cliente.post(f"{BILLETERAS}/plin/eliminacion")

    assert quitar.status_code == 204
    quedan = gerente.abrir(gerente.pedir("GET", BILLETERAS), "billetera")["billeteras"]
    assert [b["tipo"] for b in quedan] == ["yape"]


def test_el_gerente_registra_su_cuenta_bancaria_cifrada(
    gerente: Cuenta, cliente: TestClient, equipo: Equipo, base: str
) -> None:
    sin_cuenta = gerente.abrir(gerente.pedir("GET", CUENTA_BANCARIA), "cuenta-bancaria")
    assert sin_cuenta == {"cuenta": None}
    datos = {
        "banco": "BCP",
        "tipo": "ahorros",
        "moneda": "PEN",
        "numero": "193-12345678-0-55",
        "cci": "00219300123456780551",
    }

    # Del BCP, la primera vez necesita la clave de internet.
    sin_clave = gerente.enviar(CUENTA_BANCARIA, datos, "cuenta-bancaria")
    assert (sin_clave.status_code, set(sin_clave.json()["fields"])) == (422, {"clave"})
    guardada = gerente.abrir(
        gerente.enviar(CUENTA_BANCARIA, {**datos, "clave": "654321"}, "cuenta-bancaria"),
        "cuenta-bancaria",
    )["cuenta"]

    assert (guardada["banco"], guardada["numero"], guardada["cci"], guardada["con_clave"]) == (
        "BCP",
        "19312345678055",
        "00219300123456780551",
        True,
    )
    assert "clave" not in guardada
    [(cifrada, clave)] = consultar(base, "SELECT datos_cifrados, clave_cifrada FROM cuenta_pago")
    assert b"19312345678055" not in bytes(cifrada)
    assert b"654321" not in bytes(clave)
    # Sin clave se conserva la guardada; con otro banco se borra.
    otra = gerente.enviar(CUENTA_BANCARIA, {**datos, "tipo": "corriente"}, "cuenta-bancaria")
    assert gerente.abrir(otra, "cuenta-bancaria")["cuenta"]["con_clave"] is True
    bbva = gerente.enviar(CUENTA_BANCARIA, {**datos, "banco": "BBVA"}, "cuenta-bancaria")
    assert gerente.abrir(bbva, "cuenta-bancaria")["cuenta"]["con_clave"] is False
    assert consultar(base, "SELECT clave_cifrada FROM cuenta_pago") == [(None,)]
    invalida = gerente.enviar(
        CUENTA_BANCARIA, {**datos, "cci": "123", "clave": "12"}, "cuenta-bancaria"
    )
    assert (invalida.status_code, invalida.json()["fields"]) == (
        422,
        {"cci": "El CCI tiene 20 dígitos."},
    )
    clave_corta = gerente.enviar(CUENTA_BANCARIA, {**datos, "clave": "12"}, "cuenta-bancaria")
    assert clave_corta.json()["fields"] == {"clave": "La clave de internet del BCP son 6 dígitos."}
    assert gerente.cliente.post(f"{CUENTA_BANCARIA}/eliminacion").status_code == 204
    asistente = Cuenta(sesion(cliente, equipo.asistente), equipo.asistente.id)
    assert asistente.pedir("GET", CUENTA_BANCARIA).status_code == 403


def test_la_asistente_no_configura_y_el_gerente_no_yapea(
    gerente: Cuenta, cliente: TestClient, equipo: Equipo, celular: CelularFalso
) -> None:
    deuda = deuda_de(gerente.cliente, 1)
    yapear = gerente.cliente.post(YAPEOS, json={"deuda_id": deuda["id"], "cuota": 1})
    assert (yapear.status_code, yapear.json()["code"]) == (403, "SIN_PERMISO")

    asistente = Cuenta(sesion(cliente, equipo.asistente), equipo.asistente.id)
    respuesta = configurar(asistente, CLAVE)
    assert (respuesta.status_code, respuesta.json()["code"]) == (403, "SIN_PERMISO")


def test_la_asistente_yapea_al_proveedor_y_el_pago_queda_confirmado(
    gerente: Cuenta, cliente: TestClient, equipo: Equipo, celular: CelularFalso
) -> None:
    gerente.abrir(gerente.enviar(PROVEEDORES, DATOS, "proveedor"), "proveedor")
    deuda = deuda_de(gerente.cliente, 2)
    asistente = sesion(cliente, equipo.asistente)

    sin_clave = asistente.get(f"/api/v1/yape/destinos/{deuda['id']}").json()
    # Más de S/ 10 y el proveedor tiene cuenta: sin nada configurado, se ofrece la transferencia.
    assert (sin_clave["proveedor"], sin_clave["numero"], sin_clave["importe"]) == (
        "Hidrandina",
        "Cta. •••• 7012",
        "182.40",
    )
    assert (sin_clave["conectado"], sin_clave["configurado"]) == (True, False)
    gerente = Cuenta(sesion(cliente, equipo.gerente), equipo.gerente.id)
    gerente.abrir(configurar(gerente, CLAVE), "billetera")
    asistente = sesion(cliente, equipo.asistente)
    # El gerente solo configuró Yape: se paga por Yape.
    destino = asistente.get(f"/api/v1/yape/destinos/{deuda['id']}").json()
    assert (destino["numero"], destino["configurado"]) == ("*** *** 321", True)

    # La constancia se lee como un voucher de Yape por la cuota.
    voucher(asistente)
    yapeo = asistente.post(YAPEOS, json={"deuda_id": deuda["id"], "cuota": 1})
    assert yapeo.status_code == 202, yapeo.json()
    terminado = asistente.get(f"{YAPEOS}/{yapeo.json()['id']}").json()

    assert celular.claves == [CLAVE]
    assert (terminado["paso"], terminado["envio"]) == ("listo", "si")
    assert terminado["comprobante_id"]

    pago = asistente.post(f"{YAPEOS}/{terminado['id']}/pago")

    assert pago.status_code == 201, pago.json()
    assert (pago.json()["estado"], pago.json()["importe"]) == ("confirmado", "182.40")
    otra_vez = asistente.post(YAPEOS, json={"deuda_id": deuda["id"], "cuota": 1})
    assert (otra_vez.status_code, otra_vez.json()["code"]) == (409, "CUOTA_YA_PAGADA")
    gerente = sesion(cliente, equipo.gerente)
    assert not gerente.get(PAGOS, params={"estado": "por_verificar"}).json()
    [aviso] = [n for n in notificaciones(gerente) if n["titulo"] == "Tu asistente pagó con Yape"]
    assert "182.40" in aviso["cuerpo"]


def test_la_asistente_paga_por_transferencia_bcp_a_un_proveedor_que_solo_tiene_cuenta(
    gerente: Cuenta, cliente: TestClient, equipo: Equipo, celular: CelularFalso
) -> None:
    # La cuenta del gerente está a su nombre en su banca: se verifica al registrarla.
    bcp = CelularBcpFalso(
        imagen=imagen(901, "JPEG"), titular_cuentas={"57003860591040": "VALENTINA RAMOS"}
    )
    yapeos = cliente.app.state.contenedor.yapeos  # type: ignore[attr-defined]
    yapeos._celular_bcp = bcp
    solo_cuenta = {**DATOS, "billetera": None}
    gerente.abrir(gerente.enviar(PROVEEDORES, solo_cuenta, "proveedor"), "proveedor")
    cuenta = {"banco": "BCP", "tipo": "ahorros", "moneda": "PEN", "numero": "57003860591040"}
    gerente.abrir(
        gerente.enviar(CUENTA_BANCARIA, {**cuenta, "clave": "654321"}, "cuenta-bancaria"),
        "cuenta-bancaria",
    )
    gerente.abrir(configurar(gerente, CLAVE), "billetera")
    deuda = deuda_de(gerente.cliente, 5)
    asistente = sesion(cliente, equipo.asistente)

    destino = asistente.get(f"/api/v1/yape/destinos/{deuda['id']}").json()
    assert (destino["billetera"], destino["numero"], destino["configurado"]) == (
        "bcp",
        "Cta. •••• 7012",
        True,
    )
    voucher(asistente)
    yapeo = asistente.post(YAPEOS, json={"deuda_id": deuda["id"], "cuota": 1})
    assert yapeo.status_code == 202, yapeo.json()
    terminado = asistente.get(f"{YAPEOS}/{yapeo.json()['id']}").json()

    [(numero, titulares, clave, pin)] = bcp.transferencias
    assert (numero, clave, pin) == ("1931234567012", "654321", CLAVE)
    assert "Hidrandina S.A." in titulares
    assert (terminado["paso"], terminado["envio"], terminado["operacion"]) == (
        "listo",
        "si",
        "02354845",
    )
    pago = asistente.post(f"{YAPEOS}/{terminado['id']}/pago")
    assert pago.status_code == 201, pago.json()
    gerente_sesion = sesion(cliente, equipo.gerente)
    avisos = [n["titulo"] for n in notificaciones(gerente_sesion)]
    assert "Tu asistente pagó con transferencia BCP" in avisos


def test_sin_proveedor_con_yape_no_hay_destino(
    gerente: Cuenta, cliente: TestClient, equipo: Equipo, celular: CelularFalso
) -> None:
    deuda = deuda_de(gerente.cliente, 3)
    asistente = sesion(cliente, equipo.asistente)

    respuesta = asistente.get(f"/api/v1/yape/destinos/{deuda['id']}")

    assert (respuesta.status_code, respuesta.json()["code"]) == (404, "SIN_DESTINO_YAPE")


def test_apagado_no_esta_disponible(gerente: Cuenta, cliente: TestClient, equipo: Equipo) -> None:
    # Sin YAPE_HABILITADO no hay celular, aunque el .env de esta PC lo habilite.
    cliente.app.state.contenedor.yapeos._celular = None  # type: ignore[attr-defined]
    deuda = deuda_de(gerente.cliente, 4)
    asistente = sesion(cliente, equipo.asistente)

    respuesta = asistente.get(f"/api/v1/yape/destinos/{deuda['id']}")

    assert (respuesta.status_code, respuesta.json()["code"]) == (404, "YAPE_NO_DISPONIBLE")


def test_la_factura_de_un_proveedor_registrado_se_paga_sin_esperar_al_gerente(
    gerente: Cuenta, cliente: TestClient, equipo: Equipo
) -> None:
    from tests.test_deudas import registrar, subir

    gerente.abrir(gerente.enviar(PROVEEDORES, DATOS, "proveedor"), "proveedor")
    asistente = sesion(cliente, equipo.asistente)
    documento = subir(asistente, imagen(42))

    # Con el código de pago corregido a mano esperaría al gerente; de un proveedor suyo, no.
    respuesta = registrar(asistente, documento["id"], codigo_pago="11112222")

    assert respuesta.status_code == 201, respuesta.json()
    deuda = respuesta.json()["deuda"]
    assert (deuda["estado"], deuda["motivos"]) == ("registrada", [])
