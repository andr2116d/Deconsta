"""Consulta del panel de inicio: el gerente ve su resumen; la asistente, su jornada."""

from collections.abc import Callable
from dataclasses import dataclass
from datetime import date
from uuid import UUID
from zoneinfo import ZoneInfo

from app.acceso.aplicacion.autenticar import SesionActiva
from app.acceso.dominio.modelos import Rol
from app.acceso.dominio.puertos import Reloj
from app.categorias.aplicacion.categorias import espacio_de
from app.core.fechas import fin_de_mes
from app.panel.dominio.modelos import PanelAsistente, PanelGerente
from app.panel.dominio.puertos import UnidadPanel

# Cuántas cuotas por pagar lista el panel: de sobra para un mes de un hogar o un negocio pequeño.
CUOTAS_PANEL = 100


@dataclass(frozen=True)
class Panel:
    hoy: date
    gerente: PanelGerente | None
    asistente: PanelAsistente | None
    # El nombre de cada cuenta que aparece en el panel.
    nombres: dict[UUID, str]


class ConsultarPanel:
    def __init__(self, unidad: Callable[[], UnidadPanel], reloj: Reloj, zona: ZoneInfo) -> None:
        self._unidad = unidad
        self._reloj = reloj
        self._zona = zona

    def ejecutar(self, sesion: SesionActiva) -> Panel:
        hoy = self._reloj().astimezone(self._zona).date()
        # Como en «Por pagar»: lo del mes en curso y lo atrasado; lo de meses siguientes, no.
        hasta = fin_de_mes(hoy)
        usuario = sesion.usuario
        gerente_id = espacio_de(sesion)
        with self._unidad() as uow:
            panel = uow.panel
            if usuario.rol is Rol.GERENTE:
                por_pagar, cuotas, vencidas = panel.por_pagar(gerente_id, hoy, hasta)
                pagado, pagos = panel.pagado_entre(gerente_id, hoy.replace(day=1), hoy)
                pendientes = sorted(
                    panel.pendientes(gerente_id), key=lambda p: (p.vence_el, p.desde)
                )
                lista = panel.proximas(gerente_id, CUOTAS_PANEL, hasta, hoy)
                mes = panel.cifras_mes(gerente_id, hoy.replace(day=1), hasta, hoy)
                resumen = PanelGerente(
                    por_pagar,
                    cuotas,
                    vencidas,
                    pagado,
                    pagos,
                    pendientes,
                    lista,
                    mes,
                    panel.moras_pendientes(gerente_id),
                )
                ids = {p.por for p in pendientes} | {c.pedido_a for c in lista if c.pedido_a}
                jornada = None
            else:
                _, cuotas, _ = panel.por_pagar(gerente_id, hoy, hasta)
                lista = panel.proximas(gerente_id, CUOTAS_PANEL, hasta, hoy)
                jornada = PanelAsistente(
                    cuotas,
                    panel.devueltas(gerente_id),
                    panel.en_espera_de(usuario.id),
                    lista,
                    panel.limite(gerente_id),
                    panel.moras_pendientes(gerente_id),
                )
                ids = {gerente_id} | {c.pedido_a for c in lista if c.pedido_a}
                resumen = None
            nombres = {}
            for cuenta_id in ids:
                ficha = uow.cuentas.ficha(cuenta_id)
                nombres[cuenta_id] = (
                    f"{ficha.datos.nombres} {ficha.datos.apellidos}"
                    if ficha
                    else "Cuenta eliminada"
                )
        return Panel(hoy, resumen, jornada, nombres)
