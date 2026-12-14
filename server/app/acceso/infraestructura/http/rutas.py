"""Rutas HTTP del acceso.

Resultados del inicio de sesión: 200 con la sesión (pasos_pendientes indica qué falta del primer
ingreso: aceptar los documentos vigentes; debe_cambiar_contrasena, si sigue la temporal), 422
CAMPOS_OBLIGATORIOS, 401 CREDENCIALES_INCORRECTAS, 423 CUENTA_BLOQUEADA,
429 DEMASIADAS_SOLICITUDES con Retry-After, 503 SERVICIO_NO_DISPONIBLE y 500 ERROR_INTERNO.

Con un paso pendiente, las rutas de trabajo responden 403 INCORPORACION_PENDIENTE con pending_steps.
"""

from typing import Any
from uuid import UUID

from fastapi import APIRouter, Request, Response, status

from app.acceso.infraestructura.http.cookie import borrar_cookie_sesion, poner_cookie_sesion
from app.acceso.infraestructura.http.dependencias import (
    ContenedorDep,
    OrigenDep,
    SesionDep,
    SesionHabilitadaDep,
)
from app.acceso.infraestructura.http.esquemas import (
    AceptacionEntrada,
    CambioContrasenaEntrada,
    DocumentoSalida,
    ErrorSalida,
    EspacioSalida,
    IngresoEntrada,
    IngresoSalida,
    SesionAbiertaSalida,
    SesionesCerradasSalida,
    SesionSalida,
    UsuarioSalida,
)
from app.acceso.infraestructura.http.navegador import describir_navegador

router = APIRouter(tags=["acceso"])

ERRORES: dict[int | str, dict[str, Any]] = {
    codigo: {"model": ErrorSalida} for codigo in (400, 401, 403, 404, 409, 422, 423, 429, 503)
}


@router.post("/auth/login", responses=ERRORES)
def iniciar_sesion(
    datos: IngresoEntrada,
    request: Request,
    response: Response,
    contenedor: ContenedorDep,
    ip: OrigenDep,
) -> IngresoSalida:
    resultado = contenedor.iniciar_sesion.ejecutar(
        datos.nombre_usuario,
        datos.contrasena,
        ip,
        recordar=datos.recordar,
        navegador=describir_navegador(request.headers.get("user-agent")),
    )
    poner_cookie_sesion(
        response, contenedor.config, resultado.token, resultado.expira_en, resultado.recordar
    )
    return IngresoSalida(
        usuario=UsuarioSalida.desde(resultado.usuario),
        debe_cambiar_contrasena=resultado.usuario.debe_cambiar_contrasena,
        pasos_pendientes=list(resultado.pasos_pendientes),
        primer_ingreso=resultado.primer_ingreso,
    )


@router.get("/auth/me", responses=ERRORES)
def sesion(
    sesion: SesionDep, request: Request, response: Response, contenedor: ContenedorDep
) -> SesionSalida:
    # El client la pide al abrir la aplicación: la cookie de una sesión mantenida se pone al día
    # aunque la última renovación haya ocurrido en una descarga o en el flujo de avisos.
    token = request.cookies.get(contenedor.config.cookie_sesion_nombre)
    if sesion.recordar and token and sesion.expira_en:
        poner_cookie_sesion(response, contenedor.config, token, sesion.expira_en, recordar=True)
    return SesionSalida.desde(sesion)


@router.post("/auth/logout", status_code=status.HTTP_204_NO_CONTENT)
def cerrar_sesion(request: Request, response: Response, contenedor: ContenedorDep) -> None:
    config = contenedor.config
    contenedor.cerrar_sesion.ejecutar(request.cookies.get(config.cookie_sesion_nombre))
    borrar_cookie_sesion(response, config)


@router.get("/auth/sesiones", responses=ERRORES)
def sesiones(sesion: SesionDep, contenedor: ContenedorDep) -> list[SesionAbiertaSalida]:
    """Dónde está abierta la sesión de la cuenta; la de este dispositivo va primero."""
    return [SesionAbiertaSalida.desde(s) for s in contenedor.consultar_sesiones.ejecutar(sesion)]


@router.post(
    "/auth/sesiones/{sesion_id}/cierre", status_code=status.HTTP_204_NO_CONTENT, responses=ERRORES
)
def cerrar_sesion_de(
    sesion_id: UUID, sesion: SesionDep, response: Response, contenedor: ContenedorDep
) -> None:
    """Cierra la sesión de un dispositivo de la cuenta. Si es la de este, equivale a salir."""
    contenedor.cerrar_sesiones.una(sesion, sesion_id)
    if sesion_id == sesion.sesion_id:
        borrar_cookie_sesion(response, contenedor.config)


@router.post("/auth/sesiones/cierre", responses=ERRORES)
def cerrar_otras_sesiones(sesion: SesionDep, contenedor: ContenedorDep) -> SesionesCerradasSalida:
    """Cierra la sesión en todos los demás dispositivos; la de este sigue abierta."""
    return SesionesCerradasSalida(cerradas=contenedor.cerrar_sesiones.las_demas(sesion))


@router.post("/auth/contrasena", responses=ERRORES)
def cambiar_contrasena(
    datos: CambioContrasenaEntrada, sesion: SesionDep, contenedor: ContenedorDep
) -> SesionSalida:
    actualizada = contenedor.cambiar_contrasena.ejecutar(
        sesion, datos.contrasena_actual, datos.contrasena_nueva
    )
    return SesionSalida.desde(actualizada)


@router.get("/documentos-legales", responses=ERRORES)
def documentos_legales(sesion: SesionDep, contenedor: ContenedorDep) -> list[DocumentoSalida]:
    """Versiones vigentes de los términos y la política, con su aceptación por esta cuenta."""
    return [DocumentoSalida.desde(d) for d in contenedor.consultar_documentos.ejecutar(sesion)]


@router.post("/documentos-legales/aceptacion", responses=ERRORES)
def aceptar_documentos(
    datos: AceptacionEntrada, sesion: SesionDep, contenedor: ContenedorDep
) -> SesionSalida:
    aceptados = {d.tipo: d.version for d in datos.documentos}
    return SesionSalida.desde(contenedor.aceptar_documentos.ejecutar(sesion, aceptados))


@router.get("/espacio", responses=ERRORES)
def espacio(sesion: SesionHabilitadaDep) -> EspacioSalida:
    """Punto de entrada al espacio de trabajo. Solo responde a cuentas que completaron su
    incorporación; los módulos de pagos todavía no están disponibles."""
    return EspacioSalida(usuario=UsuarioSalida.desde(sesion.usuario), disponible=False)
