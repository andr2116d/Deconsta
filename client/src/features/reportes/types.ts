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
  /** La mora pagada con las cuotas, la que quedó pendiente y la que corre hoy en lo vencido. */
  mora?: string
  mora_pendiente?: string
  mora_hoy?: string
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
  /** Pagada: la mora que se pagó con la cuota y la que quedó pendiente. */
  mora: string
  mora_pendiente: string
  /** La tasa diaria de la deuda; sin ella, no cobra mora. */
  mora_diaria: string | null
  /** Sin pagar: la mora que corre hoy. */
  mora_hoy: string
  /** Hasta el pago, o hasta hoy si no se pagó. */
  dias_atraso: number
  /** Pagada: lo pagado con su mora. Sin pagar: lo que se debe hoy. */
  total: string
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
