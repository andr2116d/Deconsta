<script setup lang="ts">
import { computed, onMounted, ref, watch } from 'vue'
import { RouterLink, useRoute, useRouter } from 'vue-router'

import { useSesionStore } from '@/features/acceso/stores/sesion'
import { mesDe, nombreMes } from '@/features/calendario/fechas'
import { formatearFecha } from '@/features/deudas/catalogo'
import { formatearSoles } from '@/features/reglas/importes'
import { ErrorApi } from '@/shared/api/http'
import BaseAviso from '@/shared/components/BaseAviso.vue'
import BaseBoton from '@/shared/components/BaseBoton.vue'
import BaseIcono from '@/shared/components/BaseIcono.vue'

import { consultarMes, consultarSerie } from '../api/reportes'
import BarrasEstado from '../components/BarrasEstado.vue'
import GraficoEntidades from '../components/GraficoEntidades.vue'
import GraficoMensual from '../components/GraficoMensual.vue'
import { ESTADOS_CUOTA, OTRAS, avance, claveEntidad, nombreEntidad, partesDe } from '../formato'
import type { Cifras, ReporteMes, ResumenMes, SerieMensual } from '../types'

/**
 * Reportes del gerente. Un solo gráfico de barras con dos niveles: el total que hay que pagar en
 * cada mes del último año y, al tocar un mes, a quién se le paga en ese mes. Las cifras, el estado
 * y la tabla de abajo siguen a lo elegido: el año, un mes o una entidad de ese mes. Lo elegido va
 * en la dirección (`?mes=2026-12&entidad=…`), así que el botón Atrás del navegador vuelve un nivel.
 */
const route = useRoute()
const router = useRouter()
const sesion = useSesionStore()

const serie = ref<SerieMensual | null>(null)
const cargando = ref(false)
const fallo = ref(false)
// El detalle de cada mes ya consultado: volver a un mes no lo pide otra vez.
const reportes = ref(new Map<string, ReporteMes>())
const falloMes = ref<string | null>(null)
// El mes del que se volvió: su barra recibe el foco al regresar al primer nivel.
const enfocar = ref<string | null>(null)

const meses = computed(() => serie.value?.meses ?? [])
const actual = computed(() => (serie.value ? mesDe(serie.value.hoy) : ''))
const rango = computed(() => {
  const primero = meses.value[0]
  const ultimo = meses.value[meses.value.length - 1]
  return primero && ultimo ? `${nombreMes(primero.mes)} a ${nombreMes(ultimo.mes)}` : ''
})

const textoDe = (valor: unknown) => (typeof valor === 'string' ? valor : null)
/** El mes elegido, si es uno de la serie. */
const mesElegido = computed(() => {
  const mes = textoDe(route.query.mes)
  return mes && meses.value.some((m) => m.mes === mes) ? mes : null
})
const indice = computed(() => meses.value.findIndex((m) => m.mes === mesElegido.value))
const resumenMes = computed<ResumenMes | null>(() => meses.value[indice.value] ?? null)
const reporte = computed(() =>
  mesElegido.value ? (reportes.value.get(mesElegido.value) ?? null) : null,
)
/** La entidad elegida, si es una del mes elegido. */
const entidad = computed(() => {
  const clave = textoDe(route.query.entidad)
  return clave ? (reporte.value?.entidades.find((e) => claveEntidad(e) === clave) ?? null) : null
})
const mesVecino = (paso: number) => meses.value[indice.value + paso]?.mes ?? null

const sumar = (lista: Cifras[]): Cifras => ({
  total: String(lista.reduce((t, c) => t + Number(c.total), 0)),
  pagado: String(lista.reduce((t, c) => t + Number(c.pagado), 0)),
  por_pagar: String(lista.reduce((t, c) => t + Number(c.por_pagar), 0)),
  vencido: String(lista.reduce((t, c) => t + Number(c.vencido), 0)),
  cuotas: lista.reduce((t, c) => t + c.cuotas, 0),
  cuotas_pagadas: lista.reduce((t, c) => t + c.cuotas_pagadas, 0),
})
const conCuotas = computed(() => meses.value.filter((m) => m.cuotas))
const conVencido = computed(() => meses.value.filter((m) => Number(m.vencido)).length)

/** De qué hablan las cifras y el estado: el año, el mes elegido o una entidad de ese mes. */
const ambito = computed<{ nivel: 'anio' | 'mes' | 'entidad'; titulo: string; cifras: Cifras }>(
  () => {
    if (mesElegido.value && resumenMes.value) {
      const mes = nombreMes(mesElegido.value)
      if (entidad.value) {
        return {
          nivel: 'entidad',
          titulo: `${nombreEntidad(entidad.value)} en ${mes.toLowerCase()}`,
          cifras: entidad.value,
        }
      }
      return { nivel: 'mes', titulo: mes, cifras: resumenMes.value }
    }
    return { nivel: 'anio', titulo: 'Últimos 12 meses', cifras: sumar(meses.value) }
  },
)

const tarjetas = computed(() => {
  const { nivel, cifras } = ambito.value
  const vencido = Number(cifras.vencido)
  const alerta = {
    etiqueta: 'Vencido sin pagar',
    valor: formatearSoles(vencido),
    nota: vencido ? 'Con la fecha de pago ya pasada' : 'Nada vencido',
    alerta: vencido > 0,
  }
  if (nivel === 'anio') {
    const n = conCuotas.value.length
    return [
      {
        etiqueta: 'Total del año',
        valor: formatearSoles(cifras.total),
        nota: `${n} ${n === 1 ? 'mes' : 'meses'} con cuotas`,
        alerta: false,
      },
      {
        etiqueta: 'Promedio mensual',
        valor: formatearSoles(n ? Number(cifras.total) / n : 0),
        nota: 'De los meses con cuotas',
        alerta: false,
      },
      {
        ...alerta,
        nota: conVencido.value
          ? `En ${conVencido.value} ${conVencido.value === 1 ? 'mes' : 'meses'}`
          : 'Nada vencido en el año',
      },
    ]
  }
  return [
    {
      etiqueta: 'Total a pagar',
      valor: formatearSoles(cifras.total),
      nota: `${cifras.cuotas} ${cifras.cuotas === 1 ? 'cuota' : 'cuotas'}`,
      alerta: false,
    },
    {
      etiqueta: 'Pagado',
      valor: formatearSoles(cifras.pagado),
      nota: `${avance(cifras)}% del total, ${cifras.cuotas_pagadas} de ${cifras.cuotas} cuotas`,
      alerta: false,
    },
    alerta,
  ]
})

const tituloEstado = computed(() =>
  ambito.value.nivel === 'anio' ? 'Estado del año' : `Estado: ${ambito.value.titulo}`,
)
const descripcionEstado = computed(() => {
  const { titulo, cifras } = ambito.value
  return (
    `${titulo}: ${formatearSoles(cifras.total)} en total, ` +
    `${formatearSoles(cifras.pagado)} pagado y ${formatearSoles(cifras.vencido)} vencido`
  )
})

// Del más reciente al más antiguo, como se revisan.
const recientes = computed(() => [...meses.value].reverse())
const nombres = computed(
  () => new Map((reporte.value?.entidades ?? []).map((e) => [claveEntidad(e), nombreEntidad(e)])),
)
const cuotas = computed(() =>
  (reporte.value?.cuotas ?? []).filter(
    (c) => !entidad.value || (c.entidad ?? OTRAS) === claveEntidad(entidad.value),
  ),
)
const totalCuotas = computed(() => cuotas.value.reduce((t, c) => t + Number(c.importe), 0))

// Para quien usa lector de pantalla: qué muestra el gráfico después de cada elección.
const anuncio = computed(() => {
  if (!mesElegido.value) return ''
  if (!reporte.value) return `Cargando ${nombreMes(mesElegido.value)}`
  if (entidad.value) return `Mostrando las cuotas de ${ambito.value.titulo}`
  const n = reporte.value.entidades.length
  return `${nombreMes(mesElegido.value)}: ${n} ${n === 1 ? 'entidad' : 'entidades'}`
})

function noAutenticado(error: unknown) {
  if (error instanceof ErrorApi && error.codigo === 'NO_AUTENTICADO') {
    sesion.olvidar()
    void router.replace({ name: 'inicio-sesion' })
    return true
  }
  return false
}

const grafico = ref<HTMLElement | null>(null)

function elegirMes(mes: string, llevar = false) {
  void router.push({ query: { mes } })
  if (llevar) {
    const quieto = window.matchMedia?.('(prefers-reduced-motion: reduce)').matches
    grafico.value?.scrollIntoView?.({ behavior: quieto ? 'auto' : 'smooth', block: 'start' })
  }
}
const volver = () => router.push({ query: {} })
function moverMes(paso: number) {
  const destino = mesVecino(paso)
  if (destino) void router.replace({ query: { mes: destino } })
}
const elegirEntidad = (clave: string | null) =>
  router.replace({ query: { mes: mesElegido.value, ...(clave ? { entidad: clave } : {}) } })

async function cargar() {
  cargando.value = true
  fallo.value = false
  try {
    serie.value = await consultarSerie()
  } catch (error) {
    if (noAutenticado(error)) return
    fallo.value = true
  } finally {
    cargando.value = false
  }
}

async function cargarMes(mes: string | null) {
  if (!mes || reportes.value.has(mes)) return
  falloMes.value = null
  try {
    reportes.value.set(mes, await consultarMes(mes))
  } catch (error) {
    if (noAutenticado(error)) return
    falloMes.value = mes
  }
}

watch(mesElegido, (nuevo, anterior) => {
  if (!nuevo && anterior) enfocar.value = anterior
  void cargarMes(nuevo)
})
onMounted(cargar)
</script>

<template>
  <section aria-labelledby="titulo-seccion">
    <header class="mb-6 flex flex-col gap-4 sm:mb-8 sm:flex-row sm:items-end sm:justify-between">
      <div class="flex items-start gap-4">
        <span
          aria-hidden="true"
          class="grid size-12 shrink-0 place-items-center rounded-[14px] bg-acento-suave text-acento"
        >
          <BaseIcono nombre="grafico" class="size-6" />
        </span>
        <div>
          <h1
            id="titulo-seccion"
            tabindex="-1"
            class="text-[26px] leading-tight font-extrabold tracking-[-0.03em] focus:outline-none sm:text-[32px]"
          >
            Reportes
          </h1>
          <p class="mt-1 max-w-[60ch] text-[13px] text-secundario">
            Cuánto hay que pagar cada mes, lo pagado más lo que falta. Toca un mes para ver a quién
            se le pagó, y una entidad para ver sus cuotas.
          </p>
        </div>
      </div>
      <p
        v-if="rango"
        class="inline-flex items-center gap-2 self-start rounded-full bg-white px-3.5 py-2 text-[12px] font-bold text-secundario ring-1 ring-borde sm:self-auto"
      >
        <BaseIcono nombre="calendario" class="size-4 text-acento" />
        Últimos 12 meses: {{ rango.toLowerCase() }}
      </p>
    </header>

    <div v-if="fallo && !serie" class="flex flex-col items-start gap-3">
      <BaseAviso tono="error" titulo="No pudimos cargar tus reportes" class="w-full">
        Revisa tu conexión y vuelve a intentarlo.
      </BaseAviso>
      <BaseBoton variante="secundario" :cargando="cargando" @click="cargar">
        Volver a intentar
      </BaseBoton>
    </div>

    <div
      v-else-if="!serie"
      aria-hidden="true"
      class="flex flex-col gap-4 motion-safe:animate-pulse"
    >
      <div class="h-[220px] rounded-[16px] border border-borde bg-white" />
      <div class="h-[360px] rounded-[16px] border border-borde bg-white" />
    </div>

    <template v-else>
      <div class="grid gap-4 lg:grid-cols-[minmax(0,1.4fr)_minmax(0,1fr)]">
        <section
          aria-labelledby="titulo-estado"
          class="rounded-[16px] border border-borde bg-white p-5 sm:p-6"
        >
          <h2
            id="titulo-estado"
            class="mb-4 flex min-w-0 items-center gap-2 text-[15px] font-extrabold"
          >
            <BaseIcono nombre="grafico" class="size-4 shrink-0 text-acento" />
            <span class="truncate" :title="tituloEstado">{{ tituloEstado }}</span>
          </h2>
          <BarrasEstado :partes="partesDe(ambito.cifras)" :titulo="descripcionEstado" />
        </section>
        <dl class="grid grid-cols-2 gap-3 lg:grid-cols-1">
          <div
            v-for="(t, i) in tarjetas"
            :key="t.etiqueta"
            class="rounded-[14px] border p-4"
            :class="[
              t.alerta ? 'border-error/40 bg-error-fondo' : 'border-borde bg-white',
              i === tarjetas.length - 1 ? 'col-span-2 lg:col-span-1' : '',
            ]"
          >
            <dt class="text-[12px] font-bold" :class="t.alerta ? 'text-error' : 'text-secundario'">
              {{ t.etiqueta }}
            </dt>
            <dd
              class="mt-1 text-[22px] leading-none font-extrabold tracking-[-0.02em] tabular-nums"
              :class="t.alerta ? 'text-error' : ''"
            >
              {{ t.valor }}
            </dd>
            <dd class="mt-1 text-[11px]" :class="t.alerta ? 'text-error' : 'text-secundario'">
              {{ t.nota }}
            </dd>
          </div>
        </dl>
      </div>

      <section
        ref="grafico"
        class="mt-4 scroll-mt-4 rounded-[16px] border border-borde bg-white p-5 sm:p-6"
        aria-labelledby="titulo-grafico"
        @keydown.esc="mesElegido && volver()"
      >
        <nav aria-label="Nivel del gráfico" class="mb-3 text-[12px] font-bold text-secundario">
          <ol class="flex flex-wrap items-center gap-1.5">
            <li>
              <button
                v-if="mesElegido"
                type="button"
                class="cursor-pointer hover:text-acento hover:underline"
                @click="volver"
              >
                Últimos 12 meses
              </button>
              <span v-else aria-current="location" class="text-tinta">Últimos 12 meses</span>
            </li>
            <template v-if="mesElegido">
              <li aria-hidden="true"><BaseIcono nombre="derecha" class="size-3.5" /></li>
              <li>
                <button
                  v-if="entidad"
                  type="button"
                  class="cursor-pointer hover:text-acento hover:underline"
                  @click="elegirEntidad(null)"
                >
                  {{ nombreMes(mesElegido) }}
                </button>
                <span v-else aria-current="location" class="text-tinta">
                  {{ nombreMes(mesElegido) }}
                </span>
              </li>
            </template>
            <template v-if="entidad">
              <li aria-hidden="true"><BaseIcono nombre="derecha" class="size-3.5" /></li>
              <li aria-current="location" class="max-w-[24ch] truncate text-tinta">
                {{ nombreEntidad(entidad) }}
              </li>
            </template>
          </ol>
        </nav>

        <div class="mb-5 flex flex-col gap-3 sm:flex-row sm:items-start sm:justify-between">
          <div class="flex items-start gap-3">
            <button
              v-if="mesElegido"
              type="button"
              aria-label="Volver a todos los meses"
              class="grid size-10 shrink-0 cursor-pointer place-items-center rounded-full text-acento ring-1 ring-borde transition-colors hover:bg-acento-suave"
              @click="volver"
            >
              <BaseIcono nombre="izquierda" class="size-4" />
            </button>
            <div>
              <h2
                id="titulo-grafico"
                class="flex items-center gap-2 text-[15px] font-extrabold tracking-[-0.01em]"
              >
                <BaseIcono
                  :nombre="mesElegido ? 'proveedor' : 'calendario'"
                  class="size-4 text-acento"
                />
                {{
                  mesElegido
                    ? `A quién se paga en ${nombreMes(mesElegido).toLowerCase()}`
                    : 'Total a pagar por mes'
                }}
              </h2>
              <p class="text-[12px] text-secundario">
                {{
                  mesElegido
                    ? 'Lo pagado y lo que falta, por entidad. Toca una para ver solo sus cuotas.'
                    : 'Lo pagado más lo que falta de cada mes. Toca un mes para ver a quién se le pagó.'
                }}
              </p>
            </div>
          </div>

          <div v-if="mesElegido" class="flex flex-wrap items-center gap-2 sm:justify-end">
            <div class="flex items-center gap-1">
              <button
                v-for="paso in [-1, 1]"
                :key="paso"
                type="button"
                :disabled="!mesVecino(paso)"
                :aria-label="
                  mesVecino(paso)
                    ? `Ver ${nombreMes(mesVecino(paso)!)}`
                    : paso < 0
                      ? 'Mes anterior'
                      : 'Mes siguiente'
                "
                class="grid size-10 cursor-pointer place-items-center rounded-[9px] border border-borde bg-white text-secundario transition-colors enabled:hover:border-acento enabled:hover:text-acento disabled:cursor-not-allowed disabled:opacity-40"
                @click="moverMes(paso)"
              >
                <BaseIcono :nombre="paso < 0 ? 'izquierda' : 'derecha'" class="size-4" />
              </button>
            </div>
            <RouterLink
              :to="{ name: 'reporte-mes', params: { mes: mesElegido } }"
              class="inline-flex min-h-10 items-center gap-2 rounded-[9px] bg-acento px-3.5 text-[13px] font-bold text-white transition-colors hover:bg-acento/90"
            >
              <BaseIcono nombre="documento" class="size-4" />
              Detalle y PDF
            </RouterLink>
          </div>
        </div>

        <Transition
          mode="out-in"
          enter-active-class="transition duration-300 ease-out motion-reduce:transition-none"
          enter-from-class="translate-y-2 opacity-0"
          leave-active-class="transition duration-150 ease-in motion-reduce:transition-none"
          leave-to-class="opacity-0"
        >
          <GraficoMensual
            v-if="!mesElegido"
            key="meses"
            :meses="serie.meses"
            :hoy="serie.hoy"
            :enfocar="enfocar"
            @elegir="elegirMes"
          />
          <div v-else :key="mesElegido">
            <div v-if="falloMes === mesElegido" class="flex flex-col items-start gap-3">
              <BaseAviso tono="error" titulo="No pudimos cargar este mes" class="w-full">
                Revisa tu conexión y vuelve a intentarlo.
              </BaseAviso>
              <BaseBoton variante="secundario" @click="cargarMes(mesElegido)">
                Volver a intentar
              </BaseBoton>
            </div>
            <div
              v-else-if="!reporte"
              aria-hidden="true"
              class="flex flex-col gap-3 motion-safe:animate-pulse"
            >
              <div v-for="n in 3" :key="n" class="h-[62px] rounded-[12px] bg-fondo" />
            </div>
            <GraficoEntidades
              v-else
              :entidades="reporte.entidades"
              :elegida="entidad ? claveEntidad(entidad) : null"
              @elegir="elegirEntidad"
            />
          </div>
        </Transition>
        <p class="sr-only" aria-live="polite">{{ anuncio }}</p>
      </section>

      <!-- Primer nivel: cada mes. -->
      <section
        v-if="!mesElegido"
        class="mt-4 overflow-hidden rounded-[16px] border border-borde bg-white"
        aria-labelledby="titulo-meses"
      >
        <h2
          id="titulo-meses"
          class="flex items-center gap-2 px-5 pt-5 pb-3 text-[15px] font-extrabold sm:px-6"
        >
          <BaseIcono nombre="lista" class="size-4 text-acento" />
          Detalle por mes
        </h2>
        <table class="w-full border-collapse text-left text-[13px]">
          <thead class="hidden bg-fondo text-[11px] text-secundario sm:table-header-group">
            <tr>
              <th scope="col" class="px-6 py-2.5 font-bold">Mes</th>
              <th scope="col" class="px-3 py-2.5 font-bold">Cuotas</th>
              <th scope="col" class="px-3 py-2.5 font-bold">Avance</th>
              <th scope="col" class="px-3 py-2.5 text-right font-bold">Vencido</th>
              <th scope="col" class="px-3 py-2.5 text-right font-bold">Total</th>
              <th scope="col" class="w-10 px-3 py-2.5"><span class="sr-only">Abrir</span></th>
            </tr>
          </thead>
          <tbody class="divide-y divide-borde">
            <tr
              v-for="m in recientes"
              :key="m.mes"
              class="group grid cursor-pointer grid-cols-[1fr_auto] items-center gap-x-3 gap-y-1 px-5 py-3 transition-colors hover:bg-rosa-suave sm:table-row sm:p-0"
              @click="elegirMes(m.mes, true)"
            >
              <td class="sm:px-6 sm:py-3">
                <button
                  type="button"
                  class="cursor-pointer font-extrabold focus-visible:outline-2"
                  @click.stop="elegirMes(m.mes, true)"
                >
                  {{ nombreMes(m.mes) }}
                </button>
                <span
                  v-if="m.mes === actual"
                  class="ml-2 rounded-full bg-acento-suave px-2 py-0.5 text-[10px] font-bold text-acento"
                >
                  Este mes
                </span>
              </td>
              <td class="order-3 text-[12px] text-secundario sm:px-3 sm:py-3 sm:text-[13px]">
                {{ m.cuotas }} {{ m.cuotas === 1 ? 'cuota' : 'cuotas' }}
              </td>
              <td class="order-4 col-span-2 sm:px-3 sm:py-3">
                <span v-if="m.cuotas" class="flex items-center gap-2">
                  <span class="h-1.5 w-full max-w-[140px] overflow-hidden rounded-full bg-fondo">
                    <span
                      class="block h-full rounded-full bg-exito"
                      :style="{ width: `${avance(m)}%` }"
                    />
                  </span>
                  <span class="text-[12px] font-bold text-secundario tabular-nums">
                    {{ avance(m) }}%
                  </span>
                </span>
                <span v-else class="text-[12px] text-secundario">Sin cuotas</span>
              </td>
              <td
                class="order-5 text-[12px] font-bold tabular-nums sm:px-3 sm:py-3 sm:text-right sm:text-[13px]"
                :class="Number(m.vencido) ? 'text-error' : 'text-secundario'"
              >
                <span class="sm:hidden">Vencido </span>{{ formatearSoles(m.vencido) }}
              </td>
              <td class="order-2 text-right font-extrabold tabular-nums sm:px-3 sm:py-3">
                {{ formatearSoles(m.total) }}
              </td>
              <td class="hidden sm:table-cell sm:px-3 sm:py-3">
                <BaseIcono
                  nombre="derecha"
                  class="size-4 text-acento transition-transform group-hover:translate-x-0.5 motion-reduce:transition-none"
                />
              </td>
            </tr>
          </tbody>
        </table>
      </section>

      <!-- Segundo nivel: las cuotas del mes, o solo las de la entidad elegida. -->
      <section
        v-else-if="reporte && reporte.cuotas.length"
        class="mt-4 overflow-hidden rounded-[16px] border border-borde bg-white"
        aria-labelledby="titulo-cuotas"
      >
        <h2
          id="titulo-cuotas"
          class="flex min-w-0 items-center gap-2 px-5 pt-5 pb-3 text-[15px] font-extrabold sm:px-6"
        >
          <BaseIcono nombre="lista" class="size-4 shrink-0 text-acento" />
          <span class="truncate">
            {{
              entidad
                ? `Cuotas de ${nombreEntidad(entidad)} en ${nombreMes(mesElegido).toLowerCase()}`
                : `Cuotas de ${nombreMes(mesElegido).toLowerCase()}`
            }}
          </span>
        </h2>
        <table class="w-full border-collapse text-left text-[13px]">
          <thead class="hidden bg-fondo text-[11px] text-secundario sm:table-header-group">
            <tr>
              <th scope="col" class="px-6 py-2.5 font-bold">Concepto</th>
              <th scope="col" class="px-3 py-2.5 font-bold">Vence</th>
              <th scope="col" class="px-3 py-2.5 text-right font-bold">Importe</th>
              <th scope="col" class="px-6 py-2.5 font-bold">Estado</th>
            </tr>
          </thead>
          <tbody class="divide-y divide-borde">
            <tr
              v-for="c in cuotas"
              :key="`${c.deuda_id}-${c.cuota}`"
              class="grid grid-cols-[1fr_auto] gap-x-3 gap-y-1 px-5 py-3 sm:table-row sm:p-0"
            >
              <td class="order-1 min-w-0 sm:px-6 sm:py-3">
                <strong class="block truncate font-bold">{{ c.concepto }}</strong>
                <small class="text-[11px] text-secundario">
                  {{ nombres.get(c.entidad ?? OTRAS) ?? 'Otras entidades' }}
                  <template v-if="c.cuotas > 1">, cuota {{ c.cuota }} de {{ c.cuotas }}</template>
                </small>
              </td>
              <td class="order-3 text-[12px] text-secundario sm:px-3 sm:py-3 sm:text-[13px]">
                <span class="sm:hidden">Vence el </span>{{ formatearFecha(c.vence_el) }}
              </td>
              <td class="order-2 text-right font-extrabold tabular-nums sm:px-3 sm:py-3">
                {{ formatearSoles(c.importe) }}
              </td>
              <td class="order-4 justify-self-end sm:px-6 sm:py-3">
                <span
                  class="rounded-full px-2.5 py-1 text-[11px] font-bold whitespace-nowrap"
                  :class="ESTADOS_CUOTA[c.estado].clase"
                >
                  {{ ESTADOS_CUOTA[c.estado].texto }}
                </span>
              </td>
            </tr>
          </tbody>
        </table>
        <p
          class="flex flex-wrap items-center justify-between gap-2 border-t border-borde bg-rosa-suave px-5 py-3 text-[13px] sm:px-6"
        >
          <span class="text-secundario">
            {{ cuotas.length }} {{ cuotas.length === 1 ? 'cuota' : 'cuotas' }}
          </span>
          <strong class="font-extrabold tabular-nums">{{ formatearSoles(totalCuotas) }}</strong>
        </p>
      </section>
    </template>
  </section>
</template>
