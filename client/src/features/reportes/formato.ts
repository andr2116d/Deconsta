import type { Mes } from '@/features/calendario/types'

import type { Cifras, EstadoCuotaReporte, ResumenEntidad } from './types'

const corto = new Intl.DateTimeFormat('es-PE', { month: 'short', timeZone: 'UTC' })

/** «dic», como etiqueta de una barra del gráfico. */
export const mesCorto = (mes: Mes) =>
  corto
    .format(new Date(`${mes}-01T00:00:00Z`))
    .replace('.', '')
    .toLowerCase()

/** Lo que falta pagar sin lo vencido: lo que aún está a tiempo. */
export const pendiente = (c: Pick<Cifras, 'por_pagar' | 'vencido'>) =>
  Math.max(0, Number(c.por_pagar) - Number(c.vencido))

/** Qué parte del total ya se pagó, de 0 a 100. */
export const avance = (c: Pick<Cifras, 'total' | 'pagado'>) =>
  Number(c.total) ? Math.round((Number(c.pagado) / Number(c.total)) * 100) : 0

/** La entidad «Otras» no tiene clave: esta la representa en la URL y en las listas. */
export const OTRAS = 'otras'
export const claveEntidad = (e: Pick<ResumenEntidad, 'clave'>) => e.clave ?? OTRAS
export const nombreEntidad = (e: Pick<ResumenEntidad, 'nombre'>) => e.nombre ?? 'Otras entidades'

/** Pagado, a tiempo y vencido: las tres partes del total, con su color. */
export const partesDe = (c: Cifras) => [
  { clave: 'pagado', etiqueta: 'Pagado', importe: Number(c.pagado), color: 'bg-exito' },
  {
    clave: 'a-tiempo',
    etiqueta: 'Por pagar a tiempo',
    importe: pendiente(c),
    color: 'bg-acento/40',
  },
  { clave: 'vencido', etiqueta: 'Vencido', importe: Number(c.vencido), color: 'bg-error' },
]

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
