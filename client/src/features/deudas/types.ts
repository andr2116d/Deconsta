import type { TipoDocumentoTitular } from '@/features/reglas/types'
import type { ProveedorDetectado } from '@/features/proveedores/types'

export type EstadoDocumento =
  'analizando' | 'listo' | 'ilegible' | 'repetido' | 'rechazado' | 'no_es_deuda' | 'fallido'

export type TipoDocumento =
  | 'recibo_servicio'
  | 'boleta'
  | 'factura'
  | 'cronograma'
  | 'estado_cuenta'
  | 'papeleta'
  | 'tributo'
  | 'comprobante_pago'
  | 'otro'

export type Riesgo = 'bajo' | 'medio' | 'alto'

export type LugarPago =
  'ventanilla' | 'agente' | 'banca_digital' | 'transferencia' | 'billetera' | 'debito_automatico'

export type EstadoDeuda = 'por_autorizar' | 'registrada' | 'rechazada' | 'anulada'

/** Por verificar y confirmado cuentan para su cuota; devuelto, no. */
export type EstadoPago = 'por_verificar' | 'confirmado' | 'devuelto'

export type MotivoEspera =
  'IMPORTE_SOBRE_LIMITE' | 'TITULAR_DISTINTO' | 'DOCUMENTO_DUDOSO' | 'DATOS_CORREGIDOS'

/** Capa del análisis que encontró algo. */
export type Capa = 'lectura' | 'ia' | 'metadatos'

export interface Senal {
  capa: Capa
  codigo: string
  detalle: string
  riesgo: Riesgo
}

export interface CuotaPropuesta {
  numero: number
  vence_el: string
  importe: string
}

/** Lo que se leyó del documento. Es una propuesta: quien registra la revisa. */
export interface Propuesta {
  tipo: TipoDocumento
  concepto: string | null
  emisor: string | null
  titular_nombre: string | null
  titular_tipo_documento: TipoDocumentoTitular | null
  titular_numero_documento: string | null
  codigo_pago: string | null
  numero_documento: string | null
  periodo: string | null
  importe: string | null
  vence_el: string | null
  cuotas: CuotaPropuesta[]
  /** Nombre de una categoría del espacio, o el de una nueva que convendría crear. */
  categoria: string | null
  categoria_nueva: string | null
  lugar_pago: LugarPago | null
}

export interface DeudaDelDocumento {
  id: string
  concepto: string
  registrada_en: string
}

export interface Documento {
  id: string
  estado: EstadoDocumento
  tipo_archivo: string
  nombre_archivo: string
  tamano: number
  paginas: number
  subido_en: string
  analizado_en: string | null
  riesgo: Riesgo | null
  senales: Senal[]
  propuesta: Propuesta | null
  repetido_de: DeudaDelDocumento | null
  deuda_id: string | null
  /** El proveedor registrado que emitió el documento, reconocido por su RUC. */
  proveedor?: ProveedorDetectado | null
}

export interface Cuota {
  numero: number
  vence_el: string
  importe: string
  /** Sin pago vigente, la cuota falta pagarse. */
  pago: EstadoPago | null
  /** Lo que faltó de la mora diaria cuando se pagó sin ella; "0" si nada. */
  mora_pendiente?: string
}

export interface Deuda {
  id: string
  /** null si se registró sin foto. */
  documento_id: string | null
  /** El proveedor a quien se le debe, si se eligió o se reconoció por su RUC. */
  proveedor_id: string | null
  concepto: string
  categoria_id: string | null
  tipo_documento: TipoDocumento
  importe: string
  vence_el: string
  cuotas: Cuota[]
  /** Uno o varios, sin repetir y en el orden de LUGARES_PAGO. */
  lugares_pago: LugarPago[]
  titular_nombre: string | null
  titular_tipo_documento: TipoDocumentoTitular | null
  /** Enmascarado por el backend: «•••• 8912». */
  titular_documento: string | null
  codigo_pago: string | null
  estado: EstadoDeuda
  motivos: MotivoEspera[]
  revision_pendiente: boolean
  campos_corregidos: string[]
  registrada_por: { id: string; nombre: string }
  creado_en: string
  decidida_en: string | null
  motivo_decision: string | null
  /** Días desde que venció su primera cuota, contados por el backend; null si no está vencida. */
  vencida_hace: number | null
  /** Porcentaje diario de mora («1.00»); null si no cobra. */
  mora_diaria?: string | null
  /** La mora de hoy de su primera cuota sin pagar y los días de atraso que cuenta. */
  mora_hoy?: string
  mora_dias?: number
}

export interface DeudaDetalle extends Deuda {
  documento: Documento | null
}

export interface RegistroDeuda {
  deuda: Deuda
  /** Lo que se le advierte al gerente cuando registra él mismo. */
  avisos: string[]
}

export interface CuotaNueva {
  vence_el: string
  /** En soles, como texto («182.40»). */
  importe: string
}

export interface NuevaDeuda {
  /** null para registrar sin foto (registro simple). */
  documento_id: string | null
  proveedor_id?: string | null
  concepto: string
  categoria_id: string | null
  lugares_pago: LugarPago[]
  cuotas: CuotaNueva[]
  titular_nombre: string | null
  titular_tipo_documento: TipoDocumentoTitular | null
  titular_numero_documento: string | null
  codigo_pago: string | null
  /** Porcentaje diario de mora («1», «0.5»); null si no cobra. */
  mora_diaria?: string | null
}

/** Cómo se registra una deuda en el espacio (GET /deudas/registro). */
export interface OpcionesRegistro {
  /** Foto opcional, lo mínimo y nada espera autorización. */
  simple: boolean
  /** Si se puede pagar desde el celular de pagos: con él, «Registrar y pagar». */
  pago_celular: boolean
  /** Los proveedores activos del espacio, para elegir a quién se le debe. */
  proveedores: { id: string; nombre: string; mora_diaria?: string | null }[]
  /** Para el gerente: deudas de antes del registro simple que aún esperan su autorización. */
  por_autorizar?: number
}

/** Deuda que ya usa un documento, en DOCUMENTO_YA_REGISTRADO. */
export interface DeudaExistente {
  id: string
  concepto: string
  registrada_en: string
}

export interface BloqueoRegistro {
  asistente_id: string
  bloqueado_en: string
}
