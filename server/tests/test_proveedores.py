"""Proveedores, la tarjeta de pagos y su reconocimiento en los documentos: todo viaja en sobres
cifrados y se guarda cifrado; el RUC se reconoce por su huella y el código de seguridad no sale."""

import time
from typing import Any

import pytest
from fastapi.testclient import TestClient

from tests.conftest import Equipo, consultar
from tests.dobles import imagen
from tests.sobres import Navegador
from tests.test_categorias import sesion
from tests.test_contrasena_y_desbloqueo import base_de
from tests.test_documentos import LEIDO, dobles, subir

PROVEEDORES = "/api/v1/proveedores"
TARJETA = "/api/v1/cuenta/tarjeta"
HIDRANDINA = "20132023540"
TARJETA_DE_PRUEBA = "4111111111111111"

DATOS = {
    "razon_social": "  Hidrandina   S.A. ",
    "ruc": "20132023540",
    "nombre_comercial": "Hidrandina",
    "contacto": "Mesa de partes",
    "telefono": "044-481200",
    "correo": "Pagos@Hidrandina.com.pe",
    "billetera": {"tipo": "yape", "numero": "987 654 321"},
    "cuenta": {
        "banco": "BCP",
        "tipo": "corriente",
        "moneda": "PEN",
        "numero": "193-1234567-0-12",
        "cci": "00219300123456701215",
    },
}


@pytest.fixture
def gerente(cliente: TestClient, equipo: Equipo) -> TestClient:
    dobles(cliente).revisor.datos = LEIDO
    return sesion(cliente, equipo.gerente)


class Cuenta:
    """Un gerente con su navegador: arma los sobres y abre las respuestas."""

    def __init__(self, cliente: TestClient, usuario_id: object) -> None:
        self.cliente = cliente
        self.usuario_id = usuario_id
        self.navegador = Navegador(cliente)

    def enviar(self, ruta: str, contenido: dict[str, Any], proposito: str) -> Any:
        return self.cliente.post(
            ruta,
            json=self.navegador.sobre(contenido, proposito, self.usuario_id),
            headers=self.navegador.encabezados,
        )

    def pedir(self, metodo: str, ruta: str) -> Any:
        return self.cliente.request(metodo, ruta, headers=self.navegador.encabezados)

    def abrir(self, respuesta: Any, proposito: str) -> Any:
        assert respuesta.status_code in (200, 201), respuesta.json()
        return self.navegador.abrir(respuesta.json(), proposito, self.usuario_id)


@pytest.fixture
def cuenta(gerente: TestClient, equipo: Equipo) -> Cuenta:
    return Cuenta(gerente, equipo.gerente.id)


def test_registra_un_proveedor_cifrado_y_lo_muestra_descifrado(
    cliente: TestClient, cuenta: Cuenta
) -> None:
    creado = cuenta.abrir(cuenta.enviar(PROVEEDORES, DATOS, "proveedor"), "proveedor")

    assert (creado["razon_social"], creado["ruc"], creado["correo"]) == (
        "Hidrandina S.A.",
        HIDRANDINA,
        "pagos@hidrandina.com.pe",
    )
    assert creado["billetera"] == {"tipo": "yape", "numero": "987654321"}
    assert creado["cuenta"]["numero"] == "1931234567012"
    # En la base no hay nada en claro: ni el RUC, ni la cuenta, ni el nombre.
    [fila] = consultar(base_de(cliente), "SELECT * FROM proveedor")
    crudo = b"".join(bytes(v) for v in fila if isinstance(v, bytes | memoryview))
    for claro in (HIDRANDINA, "1931234567012", "987654321", "Hidrandina"):
        assert claro.encode() not in crudo
    # La lista oculta las cuentas; el detalle las muestra.
    [resumen] = cuenta.abrir(cuenta.pedir("GET", PROVEEDORES), "proveedor")
    assert resumen["cuenta"] == {"banco": "BCP", "numero": "•••• 7012"}
    assert resumen["billetera"]["numero"] == "•••• 4321"
    detalle = cuenta.abrir(cuenta.pedir("GET", f"{PROVEEDORES}/{creado['id']}"), "proveedor")
    assert detalle["cuenta"]["cci"] == "00219300123456701215"


def test_valida_el_ruc_y_los_medios_de_pago(cuenta: Cuenta) -> None:
    malos = {
        **DATOS,
        "ruc": "20132023541",
        "billetera": {"tipo": "tunki", "numero": "12345"},
        "cuenta": {"banco": "BCP", "tipo": "ahorros", "moneda": "PEN", "numero": "12", "cci": "1"},
    }
    respuesta = cuenta.enviar(PROVEEDORES, malos, "proveedor")
    assert (respuesta.status_code, respuesta.json()["code"]) == (422, "DATOS_INVALIDOS")
    assert set(respuesta.json()["fields"]) == {
        "ruc",
        "billetera.tipo",
        "billetera.numero",
        "cuenta.numero",
        "cuenta.cci",
    }


def test_un_ruc_no_se_repite_y_se_archiva_y_reactiva(cuenta: Cuenta) -> None:
    creado = cuenta.abrir(cuenta.enviar(PROVEEDORES, DATOS, "proveedor"), "proveedor")
    repetido = cuenta.enviar(PROVEEDORES, {**DATOS, "razon_social": "Otra"}, "proveedor")
    assert (repetido.status_code, repetido.json()["code"]) == (409, "PROVEEDOR_DUPLICADO")

    archivado = cuenta.abrir(
        cuenta.pedir("POST", f"{PROVEEDORES}/{creado['id']}/archivado"), "proveedor"
    )
    assert archivado["archivado"] is True
    assert cuenta.abrir(cuenta.pedir("GET", PROVEEDORES), "proveedor") == []
    todos = cuenta.abrir(cuenta.pedir("GET", f"{PROVEEDORES}?archivados=true"), "proveedor")
    assert [p["id"] for p in todos] == [creado["id"]]
    reactivado = cuenta.abrir(
        cuenta.pedir("POST", f"{PROVEEDORES}/{creado['id']}/reactivacion"), "proveedor"
    )
    assert reactivado["archivado"] is False

    editado = cuenta.abrir(
        cuenta.enviar(
            f"{PROVEEDORES}/{creado['id']}/edicion",
            {**DATOS, "nombre_comercial": "Hidrandina Norte", "cuenta": None},
            "proveedor",
        ),
        "proveedor",
    )
    assert (editado["nombre"], editado["cuenta"]) == ("Hidrandina Norte", None)


def test_los_sobres_se_atan_a_su_cuenta_su_proposito_y_su_tiempo(
    cuenta: Cuenta, equipo: Equipo
) -> None:
    navegador = cuenta.navegador
    casos = [
        navegador.sobre(DATOS, "proveedor", equipo.asistente.id),
        navegador.sobre(DATOS, "tarjeta", equipo.gerente.id),
        navegador.sobre(
            DATOS, "proveedor", equipo.gerente.id, emitido=time.time() * 1000 - 600_000
        ),
    ]
    for sobre in casos:
        respuesta = cuenta.cliente.post(PROVEEDORES, json=sobre, headers=navegador.encabezados)
        assert (respuesta.status_code, respuesta.json()["code"]) == (400, "SOBRE_INVALIDO")
    sin_clave = cuenta.cliente.get(PROVEEDORES)
    assert (sin_clave.status_code, sin_clave.json()["code"]) == (400, "CLAVE_SOBRE_REQUERIDA")


def test_solo_el_gerente_gestiona_proveedores_y_tarjeta(
    cliente: TestClient, equipo: Equipo, gerente: TestClient
) -> None:
    asistente = Cuenta(sesion(cliente, equipo.asistente), equipo.asistente.id)
    for respuesta in (
        asistente.pedir("GET", PROVEEDORES),
        asistente.enviar(PROVEEDORES, DATOS, "proveedor"),
        asistente.pedir("GET", TARJETA),
    ):
        assert (respuesta.status_code, respuesta.json()["code"]) == (403, "SIN_PERMISO")


def test_la_tarjeta_se_guarda_cifrada_y_nunca_devuelve_el_codigo(
    cliente: TestClient, cuenta: Cuenta, equipo: Equipo
) -> None:
    assert cuenta.abrir(cuenta.pedir("GET", TARJETA), "tarjeta") == {"tarjeta": None}
    datos = {
        "numero": "4111 1111 1111 1111",
        "titular": "Otro Nombre",
        "vence_mes": "12",
        "vence_anio": "2030",
        "cvv": "123",
    }

    guardada = cuenta.abrir(cuenta.enviar(TARJETA, datos, "tarjeta"), "tarjeta")["tarjeta"]

    assert (guardada["marca"], guardada["ultimos"], guardada["vence_mes"]) == ("visa", "1111", 12)
    assert guardada["titular"] == "Valentina Ramos"
    assert "numero" not in guardada and "cvv" not in guardada
    [fila] = consultar(base_de(cliente), "SELECT datos_cifrados, cvv_cifrado FROM tarjeta_pago")
    crudo = bytes(fila[0]) + bytes(fila[1])
    assert TARJETA_DE_PRUEBA.encode() not in crudo and b"123" not in crudo

    mala = cuenta.enviar(f"{TARJETA}/revelacion", {"contrasena": "otra"}, "tarjeta-revelacion")
    assert (mala.status_code, mala.json()["code"]) == (422, "CONTRASENA_INCORRECTA")
    revelada = cuenta.abrir(
        cuenta.enviar(
            f"{TARJETA}/revelacion",
            {"contrasena": equipo.gerente.contrasena},
            "tarjeta-revelacion",
        ),
        "tarjeta-revelacion",
    )
    assert revelada == {"numero": TARJETA_DE_PRUEBA}

    assert cuenta.pedir("POST", f"{TARJETA}/eliminacion").status_code == 204
    assert cuenta.abrir(cuenta.pedir("GET", TARJETA), "tarjeta") == {"tarjeta": None}
    acciones = {a for (a,) in consultar(base_de(cliente), "SELECT accion FROM auditoria")}
    assert {"TARJETA_REGISTRADA", "TARJETA_REVELADA", "TARJETA_ELIMINADA"} <= acciones


def test_valida_la_tarjeta(cuenta: Cuenta) -> None:
    respuesta = cuenta.enviar(
        TARJETA,
        {
            "numero": "4111111111111112",
            "titular": "",
            "vence_mes": 1,
            "vence_anio": 2020,
            "cvv": "1",
        },
        "tarjeta",
    )
    assert (respuesta.status_code, respuesta.json()["code"]) == (422, "DATOS_INVALIDOS")
    # El titular no se escribe: es el gerente, con su nombre de Mis datos.
    assert set(respuesta.json()["fields"]) == {"numero", "vence", "cvv"}


def test_la_tarjeta_se_guarda_solo_si_esta_a_nombre_del_gerente(
    cliente: TestClient, cuenta: Cuenta
) -> None:
    from app.proveedores.dominio.modelos import TarjetaVerificada
    from tests.test_yape import CelularBcpFalso

    banco = CelularBcpFalso(tarjeta=None)
    cliente.app.state.contenedor.yapeos._celular_bcp = banco  # type: ignore[attr-defined]
    datos = {
        "numero": "4111 1111 1111 1111",
        "titular": "Valentina Ramos",
        "vence_mes": "12",
        "vence_anio": "2030",
        "cvv": "123",
    }

    # Para verificarla hace falta la clave de internet.
    sin_clave = cuenta.enviar(TARJETA, datos, "tarjeta")
    assert (sin_clave.status_code, set(sin_clave.json()["fields"])) == (422, {"clave"})
    corta = cuenta.enviar(TARJETA, {**datos, "clave": "12"}, "tarjeta")
    assert set(corta.json()["fields"]) == {"clave"}

    # Si no está entre las del gerente, no se guarda; el mensaje no nombra al banco.
    ajena = cuenta.enviar(TARJETA, {**datos, "clave": "654321"}, "tarjeta")
    assert (ajena.status_code, ajena.json()["code"]) == (422, "TARJETA_AJENA")
    assert ajena.json()["fields"] == {"numero": "Esta tarjeta no está a tu nombre."}
    assert consultar(base_de(cliente), "SELECT count(*) FROM tarjeta_pago") == [(0,)]

    # En la banca de otra persona, tampoco.
    banco.tarjeta = TarjetaVerificada("9091", "Cuenta Digital Soles", "MARTIN SALAS")
    otra = cuenta.enviar(TARJETA, {**datos, "clave": "654321"}, "tarjeta")
    assert (otra.status_code, otra.json()["code"]) == (422, "TARJETA_AJENA")

    banco.tarjeta = TarjetaVerificada("9091", "Cuenta Digital Soles", "VALENTINA RAMOS")
    suya = cuenta.abrir(cuenta.enviar(TARJETA, {**datos, "clave": "654321"}, "tarjeta"), "tarjeta")
    assert (suya["tarjeta"]["verificada"], suya["tarjeta"]["con_clave"]) == (True, True)
    assert "clave" not in suya["tarjeta"]
    [(clave, verificacion)] = consultar(
        base_de(cliente), "SELECT clave_cifrada, verificacion_cifrada FROM tarjeta_pago"
    )
    assert b"654321" not in bytes(clave) and b"9091" not in bytes(verificacion)

    # Registrada otra vez, sin clave usa la guardada.
    otra_vez = cuenta.enviar(TARJETA, datos, "tarjeta")
    assert cuenta.abrir(otra_vez, "tarjeta")["tarjeta"]["verificada"] is True
    assert [v[4] for v in banco.verificaciones] == ["654321"] * 4


def test_la_cuenta_del_bcp_se_guarda_solo_si_esta_a_nombre_del_gerente(
    cliente: TestClient, cuenta: Cuenta
) -> None:
    from tests.test_yape import CelularBcpFalso

    banco = CelularBcpFalso()
    cliente.app.state.contenedor.yapeos._celular_bcp = banco  # type: ignore[attr-defined]
    ruta = "/api/v1/cuenta/cuenta-bancaria"
    datos = {
        "banco": "BCP",
        "tipo": "ahorros",
        "moneda": "PEN",
        "numero": "570-05570569-0-91",
        "clave": "654321",
    }

    ajena = cuenta.enviar(ruta, datos, "cuenta-bancaria")
    assert (ajena.status_code, ajena.json()["code"]) == (422, "CUENTA_AJENA")
    assert ajena.json()["fields"] == {"numero": "Esta cuenta no está a tu nombre."}

    banco.titular_cuentas["57005570569091"] = "VALENTINA RAMOS"
    suya = cuenta.abrir(cuenta.enviar(ruta, datos, "cuenta-bancaria"), "cuenta-bancaria")
    assert suya["cuenta"]["verificada"] is True
    # Cambiar solo el tipo no la vuelve a verificar.
    otra_vez = cuenta.enviar(ruta, {**datos, "tipo": "corriente", "clave": ""}, "cuenta-bancaria")
    assert cuenta.abrir(otra_vez, "cuenta-bancaria")["cuenta"]["verificada"] is True
    assert len(banco.verificaciones_cuenta) == 2


def test_la_cuenta_del_gerente_solo_puede_ser_del_bcp_o_del_bbva(cuenta: Cuenta) -> None:
    datos = {"banco": "Interbank", "tipo": "ahorros", "moneda": "PEN", "numero": "8983012345678"}

    respuesta = cuenta.enviar("/api/v1/cuenta/cuenta-bancaria", datos, "cuenta-bancaria")

    assert (respuesta.status_code, set(respuesta.json()["fields"])) == (422, {"banco"})
    bbva = cuenta.enviar(
        "/api/v1/cuenta/cuenta-bancaria", {**datos, "banco": "BBVA"}, "cuenta-bancaria"
    )
    assert cuenta.abrir(bbva, "cuenta-bancaria")["cuenta"]["banco"] == "BBVA"


def test_reconoce_al_proveedor_por_el_ruc_del_documento(
    cliente: TestClient, cuenta: Cuenta, equipo: Equipo
) -> None:
    asistente = sesion(cliente, equipo.asistente)
    sin_proveedor = subir(asistente, imagen(41))
    assert sin_proveedor["proveedor"] is None

    creado = cuenta.abrir(cuenta.enviar(PROVEEDORES, DATOS, "proveedor"), "proveedor")
    documento = subir(asistente, imagen(42))

    assert documento["proveedor"] == {
        "id": creado["id"],
        "nombre": "Hidrandina",
        "ruc": HIDRANDINA,
    }
    # Archivado, deja de reconocerse.
    cuenta.pedir("POST", f"{PROVEEDORES}/{creado['id']}/archivado")
    otro = subir(asistente, imagen(43))
    assert otro["proveedor"] is None
