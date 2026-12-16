import base64
import os
import uuid
from collections.abc import Callable, Iterator
from dataclasses import dataclass, replace
from typing import Any
from zoneinfo import ZoneInfo

import psycopg
import pytest
from fastapi.testclient import TestClient
from redis import Redis
from sqlalchemy.engine import make_url

# Las pruebas no dependen del .env de cada desarrollador: claves nuevas en cada ejecución.
os.environ["ENTORNO"] = "pruebas"
os.environ["MIGRAR_AL_INICIAR"] = "false"
os.environ["COOKIE_SEGURA"] = "false"
os.environ["CLAVE_CIFRADO_DATOS"] = base64.b64encode(os.urandom(32)).decode()
os.environ["CLAVE_HUELLA_DATOS"] = base64.b64encode(os.urandom(32)).decode()
os.environ["CLAVE_CIFRADO_ARCHIVOS"] = base64.b64encode(os.urandom(32)).decode()
os.environ["S3_ACCESS_KEY"] = "dev"
os.environ["S3_SECRET_KEY"] = "devsecret"
# Ninguna prueba llama a la API de Claude, aunque haya una clave en el entorno.
os.environ["ANTHROPIC_API_KEY"] = ""
# Sin la clave VAPID del .env local: las pruebas que la necesitan la pasan explícitamente.
os.environ["VAPID_CLAVE_PRIVADA"] = ""
# Sin el SMTP del .env local: las pruebas reemplazan el envío o comprueban que falta.
os.environ["CORREO_SMTP_HOST"] = ""
# Nunca el celular de pagos real ni el servicio de la Mac, aunque el .env local los habilite: las
# pruebas ponen dobles donde los necesitan.
os.environ["YAPE_HABILITADO"] = "false"
os.environ["SERVICIO_PAGOS_URL"] = ""
# El registro completo (con lugares de pago, titular y autorización) es el que prueban casi todas
# las pruebas: el registro simple se prueba en test_registro_simple, encendiéndolo.
os.environ["REGISTRO_SIMPLE"] = "false"
REDIS_PRUEBAS = os.environ.get("TEST_REDIS_URL", "redis://localhost:6379/15")
os.environ["REDIS_URL"] = REDIS_PRUEBAS

URL_PRUEBAS = os.environ.get(
    "TEST_DATABASE_URL",
    "postgresql+psycopg://postgres:postgres@localhost:5432/deconsta_test",
)
os.environ["DATABASE_URL"] = URL_PRUEBAS

from app.acceso.dominio.datos_personales import DatosPersonales  # noqa: E402
from app.acceso.dominio.modelos import Rol  # noqa: E402
from app.contenedor import Contenedor, ahora_utc  # noqa: E402
from app.core.config import Settings  # noqa: E402
from app.core.database import crear_motor  # noqa: E402
from app.core.migraciones import aplicar_pendientes, conninfo  # noqa: E402
from app.documentos.aplicacion.documentos import AnalizarDocumento  # noqa: E402
from app.documentos.infraestructura.componentes import Componentes  # noqa: E402
from app.main import crear_app  # noqa: E402
from app.pagos.aplicacion.pagos import AnalizarComprobante  # noqa: E402
from app.pagos.infraestructura.persistencia import UnidadPagosSql  # noqa: E402
from app.reglas.aplicacion.modo_prueba import en_prueba  # noqa: E402
from app.reglas.infraestructura.modo_prueba import ModoPruebaSql  # noqa: E402
from tests.dobles import (  # noqa: E402
    AlmacenEnMemoria,
    ColaInmediata,
    Dobles,
    LectorDePrueba,
    PublicadorEnMemoria,
    RevisorDePrueba,
)


def _admin() -> psycopg.Connection:
    return psycopg.connect(conninfo(URL_PRUEBAS), autocommit=True)


def crear_base(plantilla: str | None = None) -> str:
    """Crea una base vacía (o copia de una plantilla) y devuelve su URL de SQLAlchemy."""
    nombre = f"deconsta_prueba_{uuid.uuid4().hex[:12]}"
    origen = f" TEMPLATE {plantilla}" if plantilla else ""
    with _admin() as conexion:
        conexion.execute(f"CREATE DATABASE {nombre}{origen}".encode())
    return make_url(URL_PRUEBAS).set(database=nombre).render_as_string(hide_password=False)


def eliminar_base(url: str) -> None:
    nombre = make_url(url).database
    with _admin() as conexion:
        conexion.execute(f"DROP DATABASE IF EXISTS {nombre} WITH (FORCE)".encode())


@pytest.fixture
def base_vacia() -> Iterator[str]:
    url = crear_base()
    yield url
    eliminar_base(url)


@pytest.fixture(scope="session")
def plantilla() -> Iterator[str]:
    """Base con todas las migraciones aplicadas; cada prueba trabaja sobre una copia."""
    url = crear_base()
    aplicar_pendientes(url)
    yield str(make_url(url).database)
    eliminar_base(url)


@pytest.fixture
def base(plantilla: str) -> Iterator[str]:
    url = crear_base(plantilla)
    yield url
    eliminar_base(url)


@pytest.fixture
def redis_limpio() -> Iterator[Redis]:
    cliente = Redis.from_url(REDIS_PRUEBAS)
    cliente.flushdb()
    yield cliente
    cliente.flushdb()
    cliente.close()


# Límites amplios por defecto: cada prueba de limitación fija los suyos.
LIMITES_AMPLIOS = {
    "limite_ingreso_por_origen": 1000,
    "limite_ingreso_por_usuario": 1000,
    "limite_cambio_contrasena": 1000,
    "limite_desbloqueo": 1000,
    "limite_actualizacion_cuenta": 1000,
    "limite_gestion_equipo": 1000,
    "limite_gestion_categorias": 1000,
    "limite_gestion_reglas": 1000,
    "limite_subida_documentos": 1000,
    "limite_gestion_deudas": 1000,
    "limite_gestion_pagos": 1000,
}

FabricaCliente = Callable[..., TestClient]


@pytest.fixture
def crear_cliente(base: str, redis_limpio: Redis) -> Iterator[FabricaCliente]:
    contenedores: list[Contenedor] = []
    motores = []

    def fabricar(**ajustes: Any) -> TestClient:
        config = Settings(database_url=base, **{**LIMITES_AMPLIOS, **ajustes})
        motor = crear_motor(config.database_url)
        motores.append(motor)
        dobles = Dobles(
            AlmacenEnMemoria(config.clave_archivos),
            LectorDePrueba(),
            RevisorDePrueba(),
            PublicadorEnMemoria(),
            ColaInmediata(),
        )
        componentes = replace(
            Componentes.crear(config, motor, redis_limpio),
            almacen=dobles.almacen,
            lector=dobles.lector,
            revisor=dobles.revisor,
            revisor_comprobantes=dobles.revisor,
            publicador=dobles.publicador,
        )
        dobles.cola.analizar = AnalizarDocumento(
            componentes.unidad,
            ahora_utc,
            componentes.publicador,
            almacen=componentes.almacen,
            inspector=componentes.inspector,
            lector=componentes.lector,
            revisor=componentes.revisor,
            huellero=componentes.cifrador,
            modo_prueba=en_prueba(ModoPruebaSql(motor)),
        )
        dobles.cola_comprobantes.analizar = AnalizarComprobante(
            lambda: UnidadPagosSql(motor, componentes.cifrador),
            ahora_utc,
            componentes.publicador,
            ZoneInfo(config.timezone),
            almacen=componentes.almacen,
            inspector=componentes.inspector,
            lector=componentes.lector,
            revisor=dobles.revisor,
            huellero=componentes.cifrador,
            modo_prueba=en_prueba(ModoPruebaSql(motor)),
        )
        contenedor = Contenedor.crear(
            config,
            componentes=componentes,
            cola=dobles.cola,
            cola_comprobantes=dobles.cola_comprobantes,
        )
        contenedores.append(contenedor)
        app = crear_app(config, contenedor)
        app.state.dobles = dobles
        return TestClient(app)

    yield fabricar
    for contenedor in contenedores:
        contenedor.cerrar()
    for motor in motores:
        motor.dispose()


@pytest.fixture
def cliente(crear_cliente: FabricaCliente) -> TestClient:
    return crear_cliente()


@dataclass(frozen=True)
class Cuenta:
    id: uuid.UUID
    usuario: str
    contrasena: str


@dataclass(frozen=True)
class Equipo:
    gerente: Cuenta
    asistente: Cuenta
    otro_gerente: Cuenta
    # Segunda asistente del mismo gerente.
    otra_asistente: Cuenta


def datos(nombres: str, apellidos: str, documento: str) -> DatosPersonales:
    return DatosPersonales.crear(
        nombres=nombres,
        apellidos=apellidos,
        correo=f"{nombres.lower()}.{documento}@ejemplo.pe",
        tipo_documento="dni",
        numero_documento=documento,
        telefono="987654321",
    )


@pytest.fixture
def equipo(cliente: TestClient) -> Equipo:
    crear = cliente.app.state.contenedor.crear_cuenta  # type: ignore[attr-defined]

    def cuenta(rol: Rol, persona: DatosPersonales, gerente: str | None = None) -> Cuenta:
        creada = crear.ejecutar(rol=rol, datos=persona, gerente_nombre_usuario=gerente)
        return Cuenta(creada.usuario.id, creada.usuario.nombre_usuario, creada.contrasena_temporal)

    gerente = cuenta(Rol.GERENTE, datos("Valentina", "Ramos", "45678912"))
    asistente = cuenta(Rol.ASISTENTE, datos("Lucía", "Vega", "41234567"), gerente.usuario)
    otro = cuenta(Rol.GERENTE, datos("Martín", "Salas", "40000001"))
    otra_asistente = cuenta(Rol.ASISTENTE, datos("Rosa", "Quispe", "42345678"), gerente.usuario)
    return Equipo(gerente, asistente, otro, otra_asistente)


def consultar(url: str, sql: str, *parametros: object) -> list[tuple[Any, ...]]:
    with psycopg.connect(conninfo(url)) as conexion:
        cursor = conexion.execute(sql.encode(), parametros or None)
        return cursor.fetchall() if cursor.description else []


def habilitar(url: str, *usuarios: uuid.UUID) -> None:
    """Deja cuentas con la contraseña cambiada y los documentos vigentes aceptados para probar
    rutas de trabajo sin repetir el flujo."""
    with psycopg.connect(conninfo(url)) as conexion:
        for usuario in usuarios:
            conexion.execute(
                "UPDATE usuario SET debe_cambiar_contrasena = false WHERE id = %s", (usuario,)
            )
            conexion.execute(
                "INSERT INTO aceptacion_documento (usuario_id, documento_id)"
                " SELECT %s, id FROM documento_legal ON CONFLICT DO NOTHING",
                (usuario,),
            )
