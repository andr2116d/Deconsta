/**
 * Cómo se ordena lo que falta pagar en el inicio: por lo que apura. Lo vencido (de este mes o de
 * antes) primero, luego lo de hoy, lo de la semana y el resto del mes.
 */

import { diasEntre, mesDe, nombreMes } from '@/features/calendario/fechas'

import type { CuotaPanel } from './types'

export type Urgencia = 'vencido' | 'hoy' | 'semana' | 'mes'

export interface GrupoCuotas {
  urgencia: Urgencia
  titulo: string
  total: number
  cuotas: CuotaPanel[]
}

/** Días de margen que cuentan como «esta semana». */
const SEMANA = 7

export function urgencia(cuota: Pick<CuotaPanel, 'vence_el'>, hoy: string): Urgencia {
  const dias = diasEntre(hoy, cuota.vence_el)
  if (dias < 0) return 'vencido'
  if (dias === 0) return 'hoy'
  return dias <= SEMANA ? 'semana' : 'mes'
}

/** Lo que suman, con la mora de hoy de las que cobran mora diaria. */
export const sumar = (cuotas: readonly Pick<CuotaPanel, 'importe' | 'total'>[]) =>
  cuotas.reduce((total, c) => total + Number(c.total ?? c.importe), 0)

/** Los grupos que tienen cuotas, en orden de urgencia. */
export function agrupar(cuotas: readonly CuotaPanel[], hoy: string): GrupoCuotas[] {
  const titulos: Record<Urgencia, string> = {
    vencido: 'Ya venció',
    hoy: 'Vence hoy',
    semana: 'En los próximos 7 días',
    mes: `Más adelante en ${nombreMes(mesDe(hoy)).split(' ')[0]?.toLowerCase()}`,
  }
  return (['vencido', 'hoy', 'semana', 'mes'] as const)
    .map((u) => {
      const delGrupo = cuotas.filter((c) => urgencia(c, hoy) === u)
      return { urgencia: u, titulo: titulos[u], total: sumar(delGrupo), cuotas: delGrupo }
    })
    .filter((g) => g.cuotas.length > 0)
}

/**
 * Lo que la asistente tiene que pagar hoy, en este orden: lo que el gerente le devolvió, lo que le
 * pidió pagar, lo vencido y lo que vence hoy. El resto del mes queda para después.
 */
export function paraHoy(cuotas: readonly CuotaPanel[], hoy: string, yo: string | undefined) {
  const prioridad = (c: CuotaPanel) => {
    if (c.devuelta) return 0
    if (c.pedido && c.pedido.asistente_id === yo) return 1
    const u = urgencia(c, hoy)
    if (u === 'vencido') return 2
    return u === 'hoy' ? 3 : null
  }
  const conPrioridad = cuotas.map((c) => ({ c, p: prioridad(c) }))
  return {
    hoy: conPrioridad
      .filter((x) => x.p !== null)
      .sort((a, b) => (a.p ?? 0) - (b.p ?? 0) || a.c.vence_el.localeCompare(b.c.vence_el))
      .map((x) => x.c),
    despues: conPrioridad.filter((x) => x.p === null).map((x) => x.c),
  }
}
