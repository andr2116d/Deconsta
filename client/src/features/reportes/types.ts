/** Mes «AAAA-MM» e importes en soles como texto con dos decimales («182.40»). */

export interface ResumenMes {
  mes: string
  total: string
  pagado: string
  /** Lo que falta pagar del mes; `vencido` es parte de esto. */
  por_pagar: string
  vencido: string
  cuotas: number
  cuotas_pagadas: number
}

export interface SerieMensual {
  hoy: string
  meses: ResumenMes[]
}

export type EstadoCuotaReporte = 'pagada' | 'por_verificar' | 'pendiente' | 'vencida'

export interface CuotaReporte {
  deuda_id: string
  concepto: string
  categoria: string | null
  cuota: number
  cuotas: number
  importe: string
  vence_el: string
  estado: EstadoCuotaReporte
  pagado_el: string | null
  pagado_por: string | null
}

export interface ReporteMes {
  hoy: string
  resumen: ResumenMes
  cuotas: CuotaReporte[]
}
