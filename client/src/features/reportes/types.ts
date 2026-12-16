/** Mes «AAAA-MM» e importes en soles como texto con dos decimales («182.40»). */

/** Las cifras de un mes o de una entidad: `total` = `pagado` + `por_pagar`. */
export interface Cifras {
  total: string
  pagado: string
  /** Lo que falta pagar; `vencido` es parte de esto. */
  por_pagar: string
  vencido: string
  cuotas: number
  cuotas_pagadas: number
}

export interface ResumenMes extends Cifras {
  mes: string
  total: string
  pagado: string
  /** Lo que falta pagar del mes; `vencido` es parte de esto. */
  por_pagar: string
  vencido: string
  cuotas: number
  cuotas_pagadas: number
  /** Lo pagado de mora por pagar tarde y lo que falta de ella. */
  mora?: string
  mora_pendiente?: string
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
  /** La `clave` de su entidad; nula: «Otras». */
  entidad: string | null
}

/**
 * Quien cobra: el proveedor registrado con el RUC del emisor del documento, o el emisor tal como
 * se leyó. Con `clave` nula, «Otras»: las deudas cuyo documento no dice quién cobra.
 */
export interface ResumenEntidad extends Cifras {
  clave: string | null
  nombre: string | null
  ruc: string | null
  proveedor: boolean
}

export interface ReporteMes {
  hoy: string
  resumen: ResumenMes
  cuotas: CuotaReporte[]
  /** De la que suma más a la que suma menos; «Otras» al final. */
  entidades: ResumenEntidad[]
}
