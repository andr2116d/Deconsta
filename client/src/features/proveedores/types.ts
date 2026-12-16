/** Proveedores y tarjeta de pagos: llegan descifrados solo dentro del navegador (sobres). */

export type TipoBilletera = 'yape' | 'plin'
export type TipoCuenta = 'ahorros' | 'corriente'
export type Moneda = 'PEN' | 'USD'

export interface BilleteraProveedor {
  tipo: TipoBilletera
  numero: string
}

export interface CuentaProveedor {
  banco: string
  tipo: TipoCuenta
  moneda: Moneda
  numero: string
  cci: string | null
}

/** La cuenta bancaria del gerente, en sus medios de pago. */
export interface CuentaPago extends CuentaProveedor {
  /** Si guarda la clave de internet (solo del BCP): con ella sus asistentes transfieren. */
  con_clave: boolean
  /** Si el servicio de pagos comprobó que está a nombre del gerente. */
  verificada: boolean
  registrada_en: string
}

/** En la lista: las cuentas y billeteras van ocultas («•••• 4821»). */
export interface ProveedorResumen {
  id: string
  nombre: string
  razon_social: string
  ruc: string
  billetera: { tipo: TipoBilletera; numero: string } | null
  cuenta: { banco: string; numero: string } | null
  archivado: boolean
}

export interface Proveedor extends Omit<ProveedorResumen, 'billetera' | 'cuenta'> {
  nombre_comercial: string | null
  contacto: string | null
  telefono: string | null
  correo: string | null
  direccion: string | null
  /** Porcentaje diario de mora que cobra; null si no cobra. */
  mora_diaria?: string | null
  billetera: BilleteraProveedor | null
  cuenta: CuentaProveedor | null
  creado_en: string
  actualizado_en: string
}

export interface DatosProveedor {
  razon_social: string
  ruc: string
  nombre_comercial: string
  contacto: string
  telefono: string
  correo: string
  direccion: string
  /** Porcentaje diario de mora («1», «0.5»); vacío si no cobra. */
  mora_diaria: string
  billetera: { tipo: TipoBilletera | ''; numero: string }
  cuenta: { banco: string; tipo: TipoCuenta | ''; moneda: Moneda | ''; numero: string; cci: string }
}

export interface TarjetaGuardada {
  marca: 'visa' | 'mastercard' | 'amex' | 'diners' | 'otra'
  ultimos: string
  titular: string
  vence_mes: number
  vence_anio: number
  /** Si el servicio de pagos comprobó que está a nombre del gerente. */
  verificada: boolean
  /** Si guarda la clave de internet con la que se verificó (nunca sale). */
  con_clave: boolean
  registrada_en: string
}

/** El proveedor registrado al que corresponde el RUC del emisor de un documento. */
export interface ProveedorDetectado {
  id: string
  nombre: string
  ruc: string
}
