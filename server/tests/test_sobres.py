"""Los sobres cifrados por sí solos: la clave pública que se publica, la ida y la vuelta con la
misma clave efímera, y el rechazo de un sobre de otra cuenta, otro propósito, alterado o vencido."""

import base64
import time

import pytest
from fastapi.testclient import TestClient

from app.core.sobre import Sobre, SobreInvalido, Sobres
from tests.sobres import Navegador

CLAVE = b"k" * 32


class _Cliente:
    """Lo mínimo que Navegador pide para leer la clave pública, sin levantar la API."""

    def __init__(self, sobres: Sobres) -> None:
        self._sobres = sobres

    def get(self, _: str) -> object:
        sobres = self._sobres

        class _Respuesta:
            @staticmethod
            def json() -> dict[str, str]:
                return {"clave_publica": sobres.clave_publica}

        return _Respuesta()


def navegador(sobres: Sobres) -> Navegador:
    return Navegador(_Cliente(sobres))  # type: ignore[arg-type]


def test_la_clave_publica_es_estable_y_se_publica(cliente: TestClient) -> None:
    assert Sobres(CLAVE).clave_publica == Sobres(CLAVE).clave_publica
    assert Sobres(CLAVE).clave_publica != Sobres(b"o" * 32).clave_publica
    respuesta = cliente.get("/api/v1/seguridad/clave-sobre")
    publica = respuesta.json()["clave_publica"]
    # Un punto P-256 sin comprimir: 65 bytes que empiezan en 0x04.
    crudo = base64.urlsafe_b64decode(publica + "=" * (-len(publica) % 4))
    assert (len(crudo), crudo[0]) == (65, 4)


def test_abre_la_ida_y_sella_la_vuelta_para_la_misma_clave() -> None:
    sobres = Sobres(CLAVE)
    nav = navegador(sobres)
    ida = nav.sobre({"cvv": "123"}, "tarjeta", "u1")

    assert sobres.abrir(Sobre(**ida), "tarjeta", "u1") == {"cvv": "123"}
    vuelta = sobres.sellar({"ultimos": "1111"}, nav.clave, "tarjeta", "u1")
    assert nav.abrir({"nonce": vuelta.nonce, "datos": vuelta.datos}, "tarjeta", "u1") == {
        "ultimos": "1111"
    }


@pytest.mark.parametrize(
    ("proposito", "cuenta", "hace_ms"),
    [("tarjeta", "otra", 0), ("proveedor", "u1", 0), ("tarjeta", "u1", 600_000)],
)
def test_rechaza_otra_cuenta_otro_proposito_o_un_sobre_vencido(
    proposito: str, cuenta: str, hace_ms: int
) -> None:
    sobres = Sobres(CLAVE)
    ida = navegador(sobres).sobre(
        {"cvv": "123"}, "tarjeta", "u1", emitido=time.time() * 1000 - hace_ms
    )
    with pytest.raises(SobreInvalido):
        sobres.abrir(Sobre(**ida), proposito, cuenta)


def test_rechaza_un_sobre_alterado() -> None:
    sobres = Sobres(CLAVE)
    ida = navegador(sobres).sobre({"cvv": "123"}, "tarjeta", "u1")
    datos = ida["datos"]
    alterado = {**ida, "datos": ("A" if datos[0] != "A" else "B") + datos[1:]}
    with pytest.raises(SobreInvalido):
        sobres.abrir(Sobre(**alterado), "tarjeta", "u1")
