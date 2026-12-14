"""Sesiones que se recuerdan («Mantener la sesión iniciada»): duran 90 días desde el último uso y
cada uso las renueva; las demás vencen a las 8 horas del ingreso y no sobreviven al navegador.
La cuenta ve dónde tiene la sesión abierta y puede cerrarla desde otro dispositivo; el dispositivo
cuya sesión se cierra deja de recibir avisos."""

import re
from datetime import timedelta
from uuid import uuid4

from fastapi.testclient import TestClient

from app.contenedor import ahora_utc
from tests.conftest import Equipo, consultar, habilitar
from tests.test_contrasena_y_desbloqueo import base_de

LOGIN = "/api/v1/auth/login"
SESIONES = "/api/v1/auth/sesiones"
CHROME_MAC = (
    "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko)"
    " Chrome/142.0.0.0 Safari/537.36"
)
EDGE_WINDOWS = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko)"
    " Chrome/142.0.0.0 Safari/537.36 Edg/142.0.0.0"
)
SAFARI_IPHONE = (
    "Mozilla/5.0 (iPhone; CPU iPhone OS 18_0 like Mac OS X) AppleWebKit/605.1.15"
    " (KHTML, like Gecko) Version/18.0 Mobile/15E148 Safari/604.1"
)
NOVENTA_DIAS = 90 * 24 * 3600


def ingresar(
    cliente: TestClient, cuenta: object, *, agente: str = CHROME_MAC, **extra: object
) -> TestClient:
    nuevo = TestClient(cliente.app, headers={"User-Agent": agente})
    habilitar(base_de(cliente), cuenta.id)  # type: ignore[attr-defined]
    respuesta = nuevo.post(
        LOGIN,
        json={
            "nombre_usuario": cuenta.usuario,  # type: ignore[attr-defined]
            "contrasena": cuenta.contrasena,  # type: ignore[attr-defined]
            **extra,
        },
    )
    assert respuesta.status_code == 200, respuesta.json()
    nuevo.ultima_cookie = respuesta.headers["set-cookie"]  # type: ignore[attr-defined]
    return nuevo


def max_age(cookie: str) -> int | None:
    encontrado = re.search(r"Max-Age=(\d+)", cookie)
    return int(encontrado.group(1)) if encontrado else None


def test_por_defecto_la_sesion_se_recuerda_90_dias(cliente: TestClient, equipo: Equipo) -> None:
    gerente = ingresar(cliente, equipo.gerente)
    # La cookie sobrevive al cierre del navegador y al apagado del equipo.
    edad = max_age(gerente.ultima_cookie)  # type: ignore[attr-defined]
    assert edad is not None and NOVENTA_DIAS - 60 <= edad <= NOVENTA_DIAS
    [(recordar, navegador)] = consultar(
        base_de(cliente),
        "SELECT recordar, navegador FROM sesion WHERE usuario_id = %s",
        equipo.gerente.id,
    )
    assert (recordar, navegador) == (True, "Chrome en macOS")


def test_sin_recordar_la_cookie_muere_con_el_navegador(cliente: TestClient, equipo: Equipo) -> None:
    gerente = ingresar(cliente, equipo.gerente, recordar=False)
    assert max_age(gerente.ultima_cookie) is None  # type: ignore[attr-defined]
    [(expira_en, creada_en)] = consultar(
        base_de(cliente),
        "SELECT expira_en, creada_en FROM sesion WHERE usuario_id = %s",
        equipo.gerente.id,
    )
    assert expira_en - creada_en == timedelta(hours=8)


def _envejecer(url: str, usuario_id: object, *, usada_hace: timedelta, vence_en: timedelta) -> None:
    ahora = ahora_utc()
    consultar(
        url,
        "UPDATE sesion SET creada_en = %s, usada_en = %s, expira_en = %s WHERE usuario_id = %s",
        ahora - usada_hace - timedelta(days=1),
        ahora - usada_hace,
        ahora + vence_en,
        usuario_id,
    )


def test_usar_la_aplicacion_renueva_la_sesion_recordada(
    cliente: TestClient, equipo: Equipo
) -> None:
    gerente = ingresar(cliente, equipo.gerente)
    url = base_de(cliente)
    # Lleva un día sin usarse y le quedan pocas horas.
    _envejecer(url, equipo.gerente.id, usada_hace=timedelta(days=1), vence_en=timedelta(hours=3))

    respuesta = gerente.get("/api/v1/auth/me")

    assert respuesta.status_code == 200
    # El plazo vuelve a ser completo, en la base y en la cookie.
    [(expira_en, usada_en)] = consultar(
        url, "SELECT expira_en, usada_en FROM sesion WHERE usuario_id = %s", equipo.gerente.id
    )
    assert expira_en - ahora_utc() > timedelta(days=89)
    assert ahora_utc() - usada_en < timedelta(minutes=1)
    edad = max_age(respuesta.headers["set-cookie"])
    assert edad is not None and edad > NOVENTA_DIAS - 60


def test_un_uso_reciente_no_vuelve_a_escribir(cliente: TestClient, equipo: Equipo) -> None:
    gerente = ingresar(cliente, equipo.gerente)
    url = base_de(cliente)
    [(antes,)] = consultar(
        url, "SELECT usada_en FROM sesion WHERE usuario_id = %s", equipo.gerente.id
    )
    respuesta = gerente.get("/api/v1/espacio")
    assert respuesta.status_code == 200
    assert "set-cookie" not in respuesta.headers
    [(despues,)] = consultar(
        url, "SELECT usada_en FROM sesion WHERE usuario_id = %s", equipo.gerente.id
    )
    assert despues == antes


def test_abrir_la_aplicacion_pone_al_dia_la_cookie(cliente: TestClient, equipo: Equipo) -> None:
    gerente = ingresar(cliente, equipo.gerente)
    edad = max_age(gerente.get("/api/v1/auth/me").headers.get("set-cookie", ""))
    assert edad is not None and edad > NOVENTA_DIAS - 60
    sin_recordar = ingresar(cliente, equipo.asistente, recordar=False)
    assert "set-cookie" not in sin_recordar.get("/api/v1/auth/me").headers


def test_la_sesion_sin_recordar_no_se_extiende(cliente: TestClient, equipo: Equipo) -> None:
    gerente = ingresar(cliente, equipo.gerente, recordar=False)
    url = base_de(cliente)
    _envejecer(url, equipo.gerente.id, usada_hace=timedelta(hours=1), vence_en=timedelta(hours=2))
    [(antes,)] = consultar(
        url, "SELECT expira_en FROM sesion WHERE usuario_id = %s", equipo.gerente.id
    )

    respuesta = gerente.get("/api/v1/auth/me")

    assert respuesta.status_code == 200
    assert "set-cookie" not in respuesta.headers
    [(despues, usada_en)] = consultar(
        url, "SELECT expira_en, usada_en FROM sesion WHERE usuario_id = %s", equipo.gerente.id
    )
    assert despues == antes
    assert ahora_utc() - usada_en < timedelta(minutes=1)


def test_la_sesion_recordada_vencida_pide_ingresar(cliente: TestClient, equipo: Equipo) -> None:
    gerente = ingresar(cliente, equipo.gerente)
    _envejecer(
        base_de(cliente),
        equipo.gerente.id,
        usada_hace=timedelta(days=91),
        vence_en=timedelta(seconds=-1),
    )
    assert gerente.get("/api/v1/auth/me").json()["code"] == "NO_AUTENTICADO"


def test_lista_los_dispositivos_con_el_actual_primero(cliente: TestClient, equipo: Equipo) -> None:
    ingresar(cliente, equipo.gerente, agente=EDGE_WINDOWS)
    ingresar(cliente, equipo.gerente, agente=SAFARI_IPHONE, recordar=False)
    mac = ingresar(cliente, equipo.gerente)
    # Las sesiones de otras cuentas no aparecen.
    ingresar(cliente, equipo.asistente)

    sesiones = mac.get(SESIONES).json()

    assert [(s["navegador"], s["actual"], s["recordar"]) for s in sesiones] == [
        ("Chrome en macOS", True, True),
        ("Safari en iPhone", False, False),
        ("Edge en Windows", False, True),
    ]


def test_cierra_la_sesion_de_otro_dispositivo(cliente: TestClient, equipo: Equipo) -> None:
    windows = ingresar(cliente, equipo.gerente, agente=EDGE_WINDOWS)
    mac = ingresar(cliente, equipo.gerente)
    asistente = ingresar(cliente, equipo.asistente)
    [_, otra] = mac.get(SESIONES).json()
    [de_la_asistente] = asistente.get(SESIONES).json()

    # Una sesión de otra cuenta o inexistente responde igual: no se encontró.
    for ajena in (de_la_asistente["id"], str(uuid4())):
        respuesta = mac.post(f"{SESIONES}/{ajena}/cierre")
        assert (respuesta.status_code, respuesta.json()["code"]) == (404, "SESION_NO_ENCONTRADA")
    assert asistente.get("/api/v1/auth/me").status_code == 200

    assert mac.post(f"{SESIONES}/{otra['id']}/cierre").status_code == 204

    assert windows.get("/api/v1/auth/me").json()["code"] == "NO_AUTENTICADO"
    assert mac.get("/api/v1/auth/me").status_code == 200
    [(motivo,)] = consultar(
        base_de(cliente),
        "SELECT motivo_revocacion FROM sesion WHERE id = %s",
        otra["id"],
    )
    assert motivo == "cierre_remoto"


def test_cerrar_la_propia_desde_la_lista_es_salir(cliente: TestClient, equipo: Equipo) -> None:
    mac = ingresar(cliente, equipo.gerente)
    [propia] = mac.get(SESIONES).json()
    respuesta = mac.post(f"{SESIONES}/{propia['id']}/cierre")
    assert respuesta.status_code == 204
    assert 'deconsta_sesion=""' in respuesta.headers["set-cookie"]
    assert mac.get("/api/v1/auth/me").status_code == 401


def test_cierra_todas_las_demas(cliente: TestClient, equipo: Equipo) -> None:
    otras = [ingresar(cliente, equipo.gerente, agente=a) for a in (EDGE_WINDOWS, SAFARI_IPHONE)]
    mac = ingresar(cliente, equipo.gerente)

    assert mac.post(f"{SESIONES}/cierre").json() == {"cerradas": 2}

    assert all(o.get("/api/v1/auth/me").status_code == 401 for o in otras)
    assert [s["actual"] for s in mac.get(SESIONES).json()] == [True]
    assert mac.post(f"{SESIONES}/cierre").json() == {"cerradas": 0}
