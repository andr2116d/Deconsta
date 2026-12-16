import type { Component } from 'vue'
import type { RouteRecordRaw } from 'vue-router'

import type { Rol } from '@/features/acceso/types'
import type { NombreIcono } from '@/shared/components/iconos'

/** Dónde aparece la sección dentro del espacio. «interna» no se lista: se llega desde otra. */
export type Ubicacion = 'pestana' | 'accion' | 'avisos' | 'cuenta' | 'interna'

type PorRol<T> = T | Record<Rol, T>

/** Páginas con pestañas: cada pestaña es una sección con su propia ruta dentro de la página. */
export type Grupo = 'cuenta' | 'configuracion'

export interface Seccion {
  /** Nombre de la ruta. */
  nombre: string
  ruta: string
  etiqueta: PorRol<string>
  /** Qué se podrá hacer en la sección cuando esté disponible. */
  descripcion: PorRol<string>
  icono: NombreIcono
  ubicacion: Ubicacion
  roles: readonly Rol[]
  /** Pantalla ya construida. Sin ella, la sección muestra que está en desarrollo. */
  vista?: () => Promise<Component>
  /** Pestaña dentro de una página con pestañas, con su nombre corto. */
  pestana?: { grupo: Grupo; etiqueta: string }
  /** Sección de la que depende: su pestaña se marca como activa. */
  padre?: string
}

/** Ruta y marco (encabezado y pestañas) de cada página con pestañas. */
const GRUPOS: Record<Grupo, { ruta: string; marco: () => Promise<Component> }> = {
  cuenta: { ruta: 'cuenta', marco: () => import('@/features/cuenta/layouts/CuentaLayout.vue') },
  configuracion: {
    ruta: 'configuracion',
    marco: () => import('@/features/espacio/layouts/ConfiguracionLayout.vue'),
  },
}
const RUTA_CUENTA = GRUPOS.cuenta.ruta

const AMBOS: readonly Rol[] = ['gerente', 'asistente']

/**
 * Secciones del espacio de trabajo. De aquí salen las rutas, las pestañas y el menú de la cuenta.
 * Ocultar una sección a un rol solo ordena la interfaz: el backend autoriza cada operación.
 */
export const SECCIONES: readonly Seccion[] = [
  {
    nombre: 'inicio',
    ruta: 'inicio',
    etiqueta: { gerente: 'Resumen', asistente: 'Mi jornada' },
    descripcion: {
      gerente: 'Lo que vence pronto, lo que espera tu decisión y lo pagado en el mes, en soles.',
      asistente: 'Tus encargos del día, ordenados por prioridad y fecha de vencimiento.',
    },
    icono: 'inicio',
    ubicacion: 'pestana',
    roles: AMBOS,
    vista: () => import('@/features/panel/views/PanelView.vue'),
  },
  {
    nombre: 'por-autorizar',
    ruta: 'por-autorizar',
    etiqueta: 'Por autorizar',
    descripcion:
      'Las deudas que superan tu límite o tienen otro titular esperarán aquí tu autorización, o su devolución con un motivo.',
    icono: 'escudo',
    ubicacion: 'pestana',
    roles: ['gerente'],
    vista: () => import('@/features/deudas/views/PorAutorizarView.vue'),
  },
  {
    nombre: 'por-verificar',
    ruta: 'por-verificar',
    etiqueta: 'Por verificar',
    descripcion:
      'Los comprobantes que adjunte tu asistente, para confirmar cada pago o devolverlo con una observación.',
    icono: 'check',
    ubicacion: 'pestana',
    roles: ['gerente'],
    vista: () => import('@/features/pagos/views/PorVerificarView.vue'),
  },
  {
    nombre: 'pagos-por-completar',
    ruta: 'pagos-por-completar',
    etiqueta: { gerente: 'Por pagar', asistente: 'Pagos por completar' },
    descripcion: {
      gerente: 'Las cuotas que faltan pagar, para pagarlas o pedir a una asistente que las pague.',
      asistente: 'Las cuotas del espacio que faltan pagar, con su vencimiento y su comprobante.',
    },
    icono: 'reloj',
    ubicacion: 'pestana',
    roles: AMBOS,
    vista: () => import('@/features/pagos/views/PagosPorCompletarView.vue'),
  },
  {
    nombre: 'registrar-pago',
    ruta: 'pagos/registrar',
    etiqueta: 'Registrar pago',
    descripcion: 'El voucher de una cuota: lo revisamos contra la cuota y registramos el pago.',
    icono: 'archivo',
    ubicacion: 'interna',
    roles: AMBOS,
    vista: () => import('@/features/pagos/views/RegistrarPagoView.vue'),
    padre: 'pagos-por-completar',
  },
  {
    nombre: 'mis-registros',
    ruta: 'mis-registros',
    etiqueta: 'Mis registros',
    descripcion: 'Las deudas que registraste y los pagos que hiciste, con su estado.',
    icono: 'documento',
    ubicacion: 'pestana',
    roles: ['asistente'],
    vista: () => import('@/features/historial/views/HistorialView.vue'),
  },
  {
    nombre: 'calendario',
    ruta: 'calendario',
    etiqueta: 'Calendario',
    descripcion: 'Los vencimientos del mes, día por día, con el detalle de cada deuda.',
    icono: 'calendario',
    ubicacion: 'pestana',
    roles: AMBOS,
    vista: () => import('@/features/calendario/views/CalendarioView.vue'),
  },
  {
    nombre: 'pagadas',
    ruta: 'pagadas',
    etiqueta: 'Pagadas',
    descripcion: 'Las deudas pagadas con el voucher o la constancia de cada pago.',
    icono: 'check',
    ubicacion: 'pestana',
    roles: ['gerente', 'asistente'],
    vista: () => import('@/features/pagos/views/PagadasView.vue'),
  },
  {
    nombre: 'historial',
    ruta: 'historial',
    etiqueta: 'Historial',
    descripcion: 'Cada deuda y cada pago, con quién hizo qué, cuándo y por qué.',
    icono: 'reloj',
    ubicacion: 'pestana',
    roles: ['gerente'],
    vista: () => import('@/features/historial/views/HistorialView.vue'),
  },
  {
    nombre: 'reportes',
    ruta: 'reportes',
    etiqueta: 'Reportes',
    descripcion:
      'El total de tus deudas de cada mes del último año y, por mes, el detalle de sus cuotas en PDF.',
    icono: 'grafico',
    ubicacion: 'pestana',
    roles: ['gerente'],
    vista: () => import('@/features/reportes/views/ReportesView.vue'),
  },
  {
    nombre: 'reporte-mes',
    ruta: 'reportes/:mes',
    etiqueta: 'Reporte del mes',
    descripcion: 'Las cuotas que vencen en el mes, con su estado y quién las pagó.',
    icono: 'grafico',
    ubicacion: 'interna',
    roles: ['gerente'],
    vista: () => import('@/features/reportes/views/ReporteMesView.vue'),
    padre: 'reportes',
  },
  {
    nombre: 'equipo',
    ruta: 'equipo',
    etiqueta: 'Mi equipo',
    descripcion:
      'Las cuentas de tus asistentes: crearlas, bloquearlas, eliminarlas y recuperarlas.',
    icono: 'equipo',
    ubicacion: 'pestana',
    roles: ['gerente'],
    vista: () => import('@/features/equipo/views/EquipoView.vue'),
  },
  {
    nombre: 'registrar-asistente',
    ruta: 'equipo/nueva',
    etiqueta: 'Registrar asistente',
    descripcion: 'Los datos de una asistente nueva y cómo entrará a Deconsta.',
    icono: 'mas',
    ubicacion: 'interna',
    roles: ['gerente'],
    vista: () => import('@/features/equipo/views/RegistrarAsistenteView.vue'),
    padre: 'equipo',
  },
  {
    nombre: 'proveedores',
    ruta: 'proveedores',
    etiqueta: 'Proveedores',
    descripcion:
      'A quiénes pagas con factura y cómo pagarles; sus facturas se reconocen por el RUC.',
    icono: 'proveedor',
    ubicacion: 'pestana',
    roles: ['gerente'],
    vista: () => import('@/features/proveedores/views/ProveedoresView.vue'),
  },
  {
    nombre: 'registrar-proveedor',
    ruta: 'proveedores/nuevo',
    etiqueta: 'Registrar proveedor',
    descripcion: 'Los datos, el contacto y los medios de pago de un proveedor nuevo.',
    icono: 'mas',
    ubicacion: 'interna',
    roles: ['gerente'],
    vista: () => import('@/features/proveedores/views/FormularioProveedorView.vue'),
    padre: 'proveedores',
  },
  {
    nombre: 'proveedor',
    ruta: 'proveedores/:id',
    etiqueta: 'Proveedor',
    descripcion: 'La ficha de un proveedor con sus medios de pago.',
    icono: 'proveedor',
    ubicacion: 'interna',
    roles: ['gerente'],
    vista: () => import('@/features/proveedores/views/ProveedorView.vue'),
    padre: 'proveedores',
  },
  {
    nombre: 'editar-proveedor',
    ruta: 'proveedores/:id/editar',
    etiqueta: 'Editar proveedor',
    descripcion: 'Los datos y los medios de pago de un proveedor.',
    icono: 'lapiz',
    ubicacion: 'interna',
    roles: ['gerente'],
    vista: () => import('@/features/proveedores/views/FormularioProveedorView.vue'),
    padre: 'proveedores',
  },
  {
    nombre: 'registrar-deuda',
    ruta: 'registrar-deuda',
    etiqueta: 'Registrar deuda',
    descripcion: 'Una deuda desde su documento: lo leemos, lo revisamos y llenamos los datos.',
    icono: 'mas',
    ubicacion: 'accion',
    roles: AMBOS,
    vista: () => import('@/features/deudas/views/RegistrarDeudaView.vue'),
  },
  {
    nombre: 'notificaciones',
    ruta: 'notificaciones',
    etiqueta: 'Notificaciones',
    descripcion:
      'Cada aviso de tu cuenta con su siguiente paso. Se conservarán aunque cierres sesión.',
    icono: 'avisos',
    ubicacion: 'avisos',
    roles: AMBOS,
    vista: () => import('@/features/notificaciones/views/NotificacionesView.vue'),
  },
  {
    nombre: 'mis-datos',
    ruta: RUTA_CUENTA,
    etiqueta: 'Mis datos personales',
    descripcion: 'Tus nombres, tu correo, tu teléfono y tu documento, para mantenerlos al día.',
    icono: 'persona',
    ubicacion: 'cuenta',
    roles: AMBOS,
    vista: () => import('@/features/cuenta/views/DatosPersonalesView.vue'),
    pestana: { grupo: 'cuenta', etiqueta: 'Mis datos' },
  },
  {
    nombre: 'acceso-cuenta',
    ruta: `${RUTA_CUENTA}/acceso`,
    etiqueta: 'Usuario y contraseña',
    descripcion: 'Tu usuario de acceso y tu contraseña.',
    icono: 'candado',
    ubicacion: 'cuenta',
    roles: AMBOS,
    vista: () => import('@/features/cuenta/views/AccesoCuentaView.vue'),
    pestana: { grupo: 'cuenta', etiqueta: 'Usuario y contraseña' },
  },
  {
    nombre: 'permisos',
    ruta: `${RUTA_CUENTA}/permisos`,
    etiqueta: 'Mi rol y permisos',
    descripcion: 'Qué puede hacer tu rol y qué le corresponde al otro.',
    icono: 'escudo',
    ubicacion: 'cuenta',
    roles: AMBOS,
    vista: () => import('@/features/cuenta/views/PermisosView.vue'),
    pestana: { grupo: 'cuenta', etiqueta: 'Mi rol y permisos' },
  },
  {
    nombre: 'pagos-cuenta',
    ruta: `${RUTA_CUENTA}/pagos`,
    etiqueta: 'Medios de pago',
    descripcion: 'Tu tarjeta, tus billeteras digitales y tu cuenta bancaria.',
    icono: 'tarjeta',
    ubicacion: 'cuenta',
    roles: ['gerente'],
    vista: () => import('@/features/proveedores/views/PagosCuentaView.vue'),
    pestana: { grupo: 'cuenta', etiqueta: 'Pagos' },
  },
  {
    nombre: 'privacidad',
    ruta: `${RUTA_CUENTA}/privacidad`,
    etiqueta: 'Privacidad y autorizaciones',
    descripcion: 'Los términos y la política que aceptaste, con su versión y su fecha.',
    icono: 'documento',
    ubicacion: 'cuenta',
    roles: AMBOS,
    vista: () => import('@/features/cuenta/views/PrivacidadView.vue'),
    pestana: { grupo: 'cuenta', etiqueta: 'Privacidad' },
  },
  {
    nombre: 'categorias-espacio',
    ruta: 'categorias',
    etiqueta: 'Categorías',
    descripcion: 'Las categorías del espacio para ordenar las deudas; puedes crear las que falten.',
    icono: 'etiqueta',
    ubicacion: 'cuenta',
    roles: ['asistente'],
    vista: () => import('@/features/categorias/views/CategoriasEspacioView.vue'),
  },
  {
    nombre: 'configuracion',
    ruta: GRUPOS.configuracion.ruta,
    etiqueta: 'Límites y categorías',
    descripcion:
      'Qué necesita tu autorización (el límite en soles y los titulares autorizados) y las categorías de tu espacio.',
    icono: 'configuracion',
    ubicacion: 'cuenta',
    roles: ['gerente'],
    vista: () => import('@/features/reglas/views/ReglasView.vue'),
    pestana: { grupo: 'configuracion', etiqueta: 'Reglas de autorización' },
  },
  {
    nombre: 'categorias',
    ruta: `${GRUPOS.configuracion.ruta}/categorias`,
    etiqueta: 'Categorías',
    descripcion: 'Las categorías que ordenan tus deudas para filtrarlas, resumirlas y exportarlas.',
    icono: 'etiqueta',
    ubicacion: 'interna',
    roles: ['gerente'],
    vista: () => import('@/features/categorias/views/CategoriasView.vue'),
    pestana: { grupo: 'configuracion', etiqueta: 'Categorías' },
  },
]

export function textoPorRol(texto: PorRol<string>, rol: Rol): string {
  return typeof texto === 'string' ? texto : texto[rol]
}

export function seccionesDe(rol: Rol, ubicacion: Ubicacion): Seccion[] {
  return SECCIONES.filter((s) => s.ubicacion === ubicacion && s.roles.includes(rol))
}

export function seccion(nombre: string): Seccion {
  const encontrada = SECCIONES.find((s) => s.nombre === nombre)
  if (!encontrada) throw new Error(`Sección desconocida: ${nombre}`)
  return encontrada
}

export const pestanasDe = (grupo: Grupo) => SECCIONES.filter((s) => s.pestana?.grupo === grupo)

function rutaDe(s: Seccion, ruta = s.ruta): RouteRecordRaw {
  return {
    path: ruta,
    name: s.nombre,
    component: s.vista ?? (() => import('./views/EnDesarrolloView.vue')),
    meta: {
      titulo: textoPorRol(s.etiqueta, 'gerente'),
      seccion: s,
      roles: s.roles,
    },
  }
}

/**
 * Rutas hijas del espacio. Las pestañas de una página («Mi cuenta», «Límites y categorías»)
 * cuelgan de una ruta padre con su propio marco, así cambiar de pestaña no rehace la página. Las
 * secciones sin pantalla dicen que están en desarrollo.
 */
export function rutasDelEspacio(): RouteRecordRaw[] {
  const paginas = (Object.keys(GRUPOS) as Grupo[]).map((grupo): RouteRecordRaw => {
    const { ruta, marco } = GRUPOS[grupo]
    const prefijo = `${ruta}/`
    return {
      path: ruta,
      component: marco,
      children: pestanasDe(grupo).map((s) =>
        rutaDe(s, s.ruta.startsWith(prefijo) ? s.ruta.slice(prefijo.length) : ''),
      ),
    }
  })
  return [...SECCIONES.filter((s) => !s.pestana).map((s) => rutaDe(s)), ...paginas]
}
