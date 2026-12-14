"""Los sobres en HTTP: la clave pública del servidor, el sobre de la solicitud y la clave efímera
del navegador para sellar la respuesta (encabezado X-Clave-Sobre).

`GET /seguridad/clave-sobre`: la clave pública ECDH del servidor, para armar los sobres.
Errores: 400 SOBRE_INVALIDO (alterado, de otra cuenta o propósito, o vencido) y 400
CLAVE_SOBRE_REQUERIDA (falta la clave efímera para cifrar la respuesta).
"""

from typing import Annotated, Any

from fastapi import APIRouter, Depends, FastAPI, Header, Request
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field

from app.core.errores import respuesta_error
from app.core.sobre import Sobre, SobreInvalido, SobreRespuesta, Sobres

ENCABEZADO = "X-Clave-Sobre"
# Una clave P-256 sin comprimir en base64url mide 87 caracteres.
LARGO_CLAVE = 87


class ClaveSobreRequerida(Exception):
    pass


class SobreEntrada(BaseModel):
    clave: str = Field(min_length=LARGO_CLAVE, max_length=LARGO_CLAVE)
    nonce: str = Field(min_length=16, max_length=16)
    datos: str = Field(min_length=24, max_length=16_384)

    def sobre(self) -> Sobre:
        return Sobre(self.clave, self.nonce, self.datos)


class SobreSalida(BaseModel):
    nonce: str
    datos: str

    @classmethod
    def desde(cls, sobre: SobreRespuesta) -> "SobreSalida":
        return cls(nonce=sobre.nonce, datos=sobre.datos)


class ClaveSobreSalida(BaseModel):
    clave_publica: str


def sobres(request: Request) -> Sobres:
    contenedor: Any = request.app.state.contenedor
    resultado: Sobres = contenedor.sobres
    return resultado


SobresDep = Annotated[Sobres, Depends(sobres)]


def clave_sobre(
    clave: Annotated[str | None, Header(alias=ENCABEZADO, max_length=LARGO_CLAVE)] = None,
) -> str:
    """La clave pública efímera del navegador, para cifrar la respuesta solo para él."""
    if not clave or len(clave) != LARGO_CLAVE:
        raise ClaveSobreRequerida()
    return clave


ClaveSobreDep = Annotated[str, Depends(clave_sobre)]

router = APIRouter(prefix="/seguridad", tags=["seguridad"])


@router.get("/clave-sobre")
def clave_publica(sobres: SobresDep) -> ClaveSobreSalida:
    return ClaveSobreSalida(clave_publica=sobres.clave_publica)


async def _sobre_invalido(_: Request, __: Exception) -> JSONResponse:
    return respuesta_error(
        400,
        "SOBRE_INVALIDO",
        "No pudimos leer los datos cifrados. Recarga la página y vuelve a intentarlo.",
    )


async def _clave_requerida(_: Request, __: Exception) -> JSONResponse:
    return respuesta_error(
        400,
        "CLAVE_SOBRE_REQUERIDA",
        "Falta la clave para cifrar la respuesta. Recarga la página y vuelve a intentarlo.",
    )


def registrar_manejadores_sobre(app: FastAPI) -> None:
    app.add_exception_handler(SobreInvalido, _sobre_invalido)
    app.add_exception_handler(ClaveSobreRequerida, _clave_requerida)
