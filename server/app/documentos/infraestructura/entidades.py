"""Quién cobra cada deuda, para mostrarlo en listas y reportes. Descifra solo el análisis del
documento de cada deuda y, si su emisor tiene el RUC de un proveedor registrado (aunque esté
archivado: lo ya pagado se le pagó a él), el nombre de ese proveedor."""

from collections.abc import Iterable
from dataclasses import replace
from typing import Protocol
from uuid import UUID

from sqlalchemy import Connection

from app.acceso.infraestructura.cifrado import CifradorDatos
from app.documentos.dominio.entidad import Entidad
from app.documentos.infraestructura.persistencia import analisis_de_json, contexto
from app.proveedores.dominio.modelos import huella_ruc
from app.proveedores.infraestructura.persistencia import RepositorioProveedoresSql


class FilaConDocumento(Protocol):
    """Una fila que trae la deuda y el análisis cifrado de su documento."""

    deuda_id: UUID
    documento_id: UUID
    analisis_cifrado: bytes | None


def entidades_de(
    conexion: Connection,
    cifrador: CifradorDatos,
    gerente_id: UUID,
    filas: Iterable[FilaConDocumento],
) -> dict[UUID, Entidad]:
    """La entidad de cada deuda de `filas` que la tiene; las demás no aparecen."""
    leidas: dict[UUID, Entidad] = {}
    for fila in filas:
        if fila.deuda_id in leidas or not fila.analisis_cifrado:
            continue
        analisis = analisis_de_json(
            cifrador.descifrar(fila.analisis_cifrado, contexto("analisis", fila.documento_id))
        )
        datos = analisis.datos
        entidad = Entidad.leida(datos.emisor, datos.emisor_ruc) if datos else None
        if entidad:
            leidas[fila.deuda_id] = entidad
    proveedores = RepositorioProveedoresSql(conexion, cifrador)
    nombres: dict[str, str | None] = {}
    for ruc in {e.ruc for e in leidas.values() if e.ruc}:
        proveedor = proveedores.por_ruc(gerente_id, cifrador.huella(huella_ruc(ruc)))
        nombres[ruc] = proveedor.nombre if proveedor else None
    return {
        deuda_id: replace(entidad, nombre=nombre, proveedor=True)
        if entidad.ruc and (nombre := nombres.get(entidad.ruc))
        else entidad
        for deuda_id, entidad in leidas.items()
    }
