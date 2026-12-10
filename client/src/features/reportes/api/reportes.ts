import { descargar, solicitar } from '@/shared/api/http'

import type { ReporteMes, SerieMensual } from '../types'

const BASE = '/reportes/mensual'

/** Los doce meses que terminan en el actual, del más antiguo al más reciente. */
export const consultarSerie = () => solicitar<SerieMensual>(BASE)

/** Las cuotas que vencen en el mes «AAAA-MM», con su estado. */
export const consultarMes = (mes: string) =>
  solicitar<ReporteMes>(`${BASE}/${encodeURIComponent(mes)}`)

/** El reporte del mes en PDF. */
export const descargarPdf = (mes: string) => descargar(`${BASE}/${encodeURIComponent(mes)}/pdf`)
