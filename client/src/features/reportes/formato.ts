import type { Mes } from '@/features/calendario/types'

import type { EstadoCuotaReporte, ResumenMes } from './types'

const corto = new Intl.DateTimeFormat('es-PE', { month: 'short', timeZone: 'UTC' })

/** «dic», como etiqueta de una barra del gráfico. */
export const mesCorto = (mes: Mes) =>
  corto
    .format(new Date(`${mes}-01T00:00:00Z`))
    .replace('.', '')
    .toLowerCase()

/** Lo que falta pagar sin lo vencido: lo que aún está a tiempo. */
export const pendiente = (m: ResumenMes) => Math.max(0, Number(m.por_pagar) - Number(m.vencido))

/** Qué parte del total ya se pagó, de 0 a 100. */
export const avance = (m: ResumenMes) =>
  Number(m.total) ? Math.round((Number(m.pagado) / Number(m.total)) * 100) : 0

/**
 * El tope del eje: el mayor total redondeado hacia arriba a 1, 2, 2.5 o 5 por una potencia de
 * diez, para que las líneas guía caigan en cifras redondas.
 */
export function topeRedondo(maximo: number): number {
  if (maximo <= 0) return 100
  const potencia = 10 ** Math.floor(Math.log10(maximo))
  const paso = [1, 2, 2.5, 5, 10].find((p) => p * potencia >= maximo) ?? 10
  return paso * potencia
}

/** «S/ 1.2 mil», para las cifras cortas del eje. */
export function solesCortos(importe: number): string {
  if (importe >= 1000) {
    const miles = importe / 1000
    return `S/ ${miles.toLocaleString('es-PE', { maximumFractionDigits: 1 })} mil`
  }
  return `S/ ${importe.toLocaleString('es-PE', { maximumFractionDigits: 0 })}`
}

export const ESTADOS_CUOTA: Record<EstadoCuotaReporte, { texto: string; clase: string }> = {
  pagada: { texto: 'Pagada', clase: 'bg-exito-fondo text-exito' },
  por_verificar: { texto: 'Por verificar', clase: 'bg-aviso-fondo text-aviso' },
  pendiente: { texto: 'Pendiente', clase: 'bg-acento-suave text-acento' },
  vencida: { texto: 'Vencida', clase: 'bg-error-fondo text-error' },
}
