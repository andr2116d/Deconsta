import type { Rol } from '@/features/acceso/types'
import type { LugarPago } from '@/features/deudas/types'

export type TipoPendiente = 'autorizar_deuda' | 'revisar_deuda' | 'verificar_pago' | 'aprobar_mora'

/** Lo que espera la decisión del gerente. */
export interface Pendiente {
  tipo: TipoPendiente
  /** El id de la deuda, del pago o de la mora, según el tipo. */
  id: string
  deuda_id: string
  concepto: string
  importe: string
  vence_el: string
  /** Quién lo dejó para el gerente. */
  por: string
  desde: string
}

export interface CuotaPanel {
  deuda_id: string
  concepto: string
  categoria_id: string | null
  cuota: number
  cuotas: number
  importe: string
  vence_el: string
  lugares_pago: LugarPago[]
  pedido: { id: string; asistente_id: string; asistente: string; nota: string | null } | null
  /** El motivo con que el gerente devolvió su último pago; null si no se devolvió. */
  devuelta: string | null
  /** Cuándo se registró la deuda (fecha y hora ISO). */
  registrada_en: string | null
  /** Quién la cobra: el proveedor registrado o el emisor del documento; null si no se sabe. */
  entidad: string | null
  /** Porcentaje diario de mora; null si no cobra. */
  mora_diaria?: string | null
  /** La mora de hoy y los días de atraso que cuenta; `total` = `importe` + `mora`. */
  mora?: string
  mora_dias?: number
  total?: string
  /** La cobra un proveedor registrado: la asistente la paga con un botón. */
  de_proveedor?: boolean
}

/** Una cuota pagada a la que le faltó mora diaria: se completa con otro voucher. */
export interface MoraPendiente {
  pago_id: string
  deuda_id: string
  concepto: string
  categoria_id: string | null
  cuota: number
  cuotas: number
  pendiente: string
  pagado_el: string
}

/** Las cuotas que vencen en el mes en curso, y lo que sigue sin pagarse de meses anteriores. */
export interface CifrasMes {
  /** `pagado` + `por_verificar` + `por_pagar`. */
  total: string
  pagado: string
  por_verificar: string
  por_pagar: string
  /** Parte de `por_pagar` cuya fecha ya pasó. */
  vencido: string
  /** Lo de meses anteriores que sigue sin pagarse; no entra en `total`. */
  atrasado: string
  cuotas_atrasadas: number
}

export interface Resumen {
  por_pagar: string
  cuotas_por_pagar: number
  vencidas: number
  pagado_mes: string
  pagos_mes: number
  pendientes: Pendiente[]
  /** Lo que falta pagar del mes en curso y lo atrasado, de la que vence antes a la que después. */
  cuotas: CuotaPanel[]
  mes: CifrasMes
  moras_pendientes?: MoraPendiente[]
}

export interface Jornada {
  por_completar: number
  /** Cuotas por pagar cuyo último pago devolvió el gerente. */
  devueltas: number
  en_manos_del_gerente: number
  gerente: string
  /** Lo que falta pagar del mes en curso y lo atrasado, de la que vence antes a la que después. */
  cuotas: CuotaPanel[]
  /** Sobre este importe, lo registrado espera autorización; null: sin límite. */
  limite: string | null
  moras_pendientes?: MoraPendiente[]
}

export interface Panel {
  hoy: string
  rol: Rol
  resumen: Resumen | null
  jornada: Jornada | null
}
