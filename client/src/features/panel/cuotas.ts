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

export const sumar = (cuotas: readonly Pick<CuotaPanel, 'importe'>[]) =>
  cuotas.reduce((total, c) => total + Number(c.importe), 0)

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

/** «Venció el 11», «vence hoy», «vence el 22», «venció en noviembre». */
export function cuandoCorto(vence: string, hoy: string): string {
  const dias = diasEntre(hoy, vence)
  if (dias === 0) return 'vence hoy'
  if (dias === -1) return 'venció ayer'
  if (dias === 1) return 'vence mañana'
  if (mesDe(vence) !== mesDe(hoy)) {
    const mes = nombreMes(mesDe(vence)).split(' ')[0]?.toLowerCase()
    return dias < 0 ? `venció en ${mes}, hace ${-dias} días` : `vence en ${mes}`
  }
  return dias < 0 ? `venció hace ${-dias} días` : `vence el ${Number(vence.slice(8))}`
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

const diaMesCorto = new Intl.DateTimeFormat('es-PE', {
  day: 'numeric',
  month: 'short',
  timeZone: 'UTC',
})

/** «22 dic». */
export const fechaCorta = (dia: string) =>
  diaMesCorto.format(new Date(`${dia}T00:00:00Z`)).replace('.', '')
