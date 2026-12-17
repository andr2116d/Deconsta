import type { Mes } from '@/features/calendario/types'

import { formatearSoles } from '@/features/reglas/importes'

import type { Cifras, CuotaReporte, EstadoCuotaReporte, ResumenEntidad } from './types'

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

/** Las tres moras de unas cifras: pagada, pendiente y la que corre hoy, en soles. */
export const moras = (c: Pick<Cifras, 'mora' | 'mora_pendiente' | 'mora_hoy'>) => ({
  pagada: Number(c.mora ?? 0),
  pendiente: Number(c.mora_pendiente ?? 0),
  hoy: Number(c.mora_hoy ?? 0),
})

/** Lo de una entidad con toda su mora: la barra crece con ella. */
export const totalConMora = (c: Cifras) => {
  const m = moras(c)
  return Number(c.total) + m.pagada + m.pendiente + m.hoy
}

/** La mora de una cuota del reporte en dos líneas: la cifra y su explicación. */
export function moraDeCuota(c: CuotaReporte): { cifra: string; detalle: string; tono: string } {
  const dias = `${c.dias_atraso} ${c.dias_atraso === 1 ? 'día' : 'días'}`
  const tasa = c.mora_diaria ? `${Number(c.mora_diaria)} %` : ''
  if (c.estado === 'pagada' || c.estado === 'por_verificar') {
    const pagada = Number(c.mora)
    const pendiente = Number(c.mora_pendiente)
    if (pagada)
      return {
        cifra: formatearSoles(c.mora),
        detalle: pendiente
          ? `pagada · faltan ${formatearSoles(c.mora_pendiente)}`
          : `pagada · ${dias} tarde`,
        tono: pendiente ? 'text-error' : 'text-aviso',
      }
    if (pendiente)
      return {
        cifra: formatearSoles(c.mora_pendiente),
        detalle: `pendiente · ${dias} tarde`,
        tono: 'text-error',
      }
    return {
      cifra: '—',
      detalle: c.dias_atraso && c.mora_diaria ? 'pagada sin mora' : 'a tiempo',
      tono: 'text-secundario',
    }
  }
  if (!c.mora_diaria)
    return {
      cifra: 'No cobra',
      detalle: c.dias_atraso ? `${dias} de atraso` : 'sin mora pactada',
      tono: 'text-secundario',
    }
  if (!Number(c.mora_hoy))
    return { cifra: '—', detalle: `${tasa} diario si se atrasa`, tono: 'text-secundario' }
  return {
    cifra: formatearSoles(c.mora_hoy),
    detalle: `a hoy · ${dias} × ${tasa}`,
    tono: 'text-error',
  }
}

/** Si la cuota cobra o cobró mora: para el filtro «Con mora». */
export const conMora = (c: CuotaReporte) =>
  Number(c.mora) > 0 || Number(c.mora_pendiente) > 0 || Number(c.mora_hoy) > 0
