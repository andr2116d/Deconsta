export type TipoNotificacion =
  | 'DEUDA_POR_AUTORIZAR'
  | 'DEUDA_REGISTRADA'
  | 'REGISTRO_BLOQUEADO'
  | 'PAGO_POR_VERIFICAR'
  | 'REGISTRO_PAGOS_BLOQUEADO'
  | 'MORA_POR_APROBAR'
  | 'MORA_COMPLETADA'
  | 'DEUDA_AUTORIZADA'
  | 'DEUDA_RECHAZADA'
  | 'DEUDA_ANULADA'
  | 'REGISTRO_DESBLOQUEADO'
  | 'REGISTRO_PAGOS_DESBLOQUEADO'
  | 'PAGO_CONFIRMADO'
  | 'PAGO_DEVUELTO'
  | 'MORA_APROBADA'
  | 'MORA_RECHAZADA'
  | 'PAGO_PEDIDO'
  | 'PEDIDO_RETIRADO'
  | 'CUOTA_VENCE_HOY'
  | 'CUOTA_VENCIDA'

export interface Notificacion {
  id: string
  tipo: TipoNotificacion
  titulo: string
  cuerpo: string
  deuda_id: string | null
  /** Cuenta a la que se refiere (la asistente bloqueada, por ejemplo). */
  cuenta_id: string | null
  creada_en: string
  leida: boolean
}

export interface Bandeja {
  notificaciones: Notificacion[]
  no_leidas: number
}
