/**
 * Pagar desde el celular: Deconsta maneja la app de Yape, la de BBVA (Plin) o la del BCP
 * (transferencia) del celular conectado por ADB a la PC.
 */

import type { TipoBilletera } from '@/features/proveedores/types'

/** Con qué se paga: la billetera del proveedor (Yape, Plin) o su cuenta del BCP en soles. */
export type MedioPago = TipoBilletera | 'bcp'

export type PasoYapeo =
  | 'abriendo'
  | 'desbloqueando'
  | 'buscando'
  | 'importe'
  | 'enviando'
  | 'constancia'
  | 'subiendo'
  | 'listo'
  | 'fallido'

/** Si el dinero salió. En duda: se tocó «Yapear» y Yape no mostró la constancia. */
export type EnvioYapeo = 'no' | 'si' | 'en_duda'

export interface DestinoYape {
  deuda_id: string
  cuota: number
  concepto: string
  proveedor: string
  /** Del celular, los tres últimos dígitos («*** *** 906»); de la cuenta, cuatro («Cta. •••• 1040»). */
  numero: string
  /** En soles, como texto: la cuota con su mora aprobada. */
  importe: string
  /** Con qué se paga: Yape con la app de Yape; Plin desde BBVA; bcp, transferencia desde el BCP. */
  billetera: MedioPago
  /** Si hay un celular autorizado por ADB. */
  conectado: boolean
  /** Si el gerente configuró ese medio con su clave. */
  configurado: boolean
}

/** Una billetera digital del gerente: su celular y si guarda clave (la clave nunca vuelve). */
export interface BilleteraGerente {
  tipo: TipoBilletera
  numero: string
  con_clave: boolean
  registrada_en: string
}

export interface BilleterasGerente {
  billeteras: BilleteraGerente[]
  /** Si esta PC tiene Pagar con Yape habilitado (YAPE_HABILITADO). */
  habilitado: boolean
}

export interface Yapeo {
  id: string
  deuda_id: string
  cuota: number
  proveedor: string
  numero: string
  importe: string
  billetera: MedioPago
  paso: PasoYapeo
  envio: EnvioYapeo
  /** El nombre que mostró Yape («Nicolas Rom*»). */
  destinatario: string | null
  /** El número de operación que mostró el banco (BCP). */
  operacion: string | null
  /** El voucher que se subió con la constancia. */
  comprobante_id: string | null
  /** El pago registrado con la constancia. */
  pago_id: string | null
  /** La constancia no se pudo subir: se descarga y se sube a mano. */
  captura: boolean
  error_codigo: string | null
  error_mensaje: string | null
  avisos: string[]
  iniciado_en: string
  terminado_en: string | null
}
