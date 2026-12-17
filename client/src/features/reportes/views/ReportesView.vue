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
import AccionesReporte from '../components/AccionesReporte.vue'
import GraficoEntidades from '../components/GraficoEntidades.vue'
import GraficoMensual from '../components/GraficoMensual.vue'
import {
  ESTADOS_CUOTA,
  OTRAS,
  avance,
  claveEntidad,
  conMora,
  moraDeCuota,
  nombreEntidad,
} from '../formato'
import type { CuotaReporte, ReporteMes, SerieMensual } from '../types'

/**
 * Reportes del gerente. Un solo gráfico de barras con dos niveles: el total que hay que pagar en
 * cada mes del último año y, al tocar un mes, a quién se le paga en ese mes. La tabla de abajo
 * sigue a lo elegido: el año, un mes o una entidad de ese mes. Lo elegido va en la dirección (`?mes=2026-12&entidad=…`), así que el botón Atrás del navegador vuelve un nivel.
 */
const route = useRoute()
const router = useRouter()
const sesion = useSesionStore()

function sesionTerminada() {
  sesion.olvidar()
  void router.replace({ name: 'inicio-sesion' })
}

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
const reporte = computed(() =>
  mesElegido.value ? (reportes.value.get(mesElegido.value) ?? null) : null,
)
/** La entidad elegida, si es una del mes elegido. */
const entidad = computed(() => {
  const clave = textoDe(route.query.entidad)
  return clave ? (reporte.value?.entidades.find((e) => claveEntidad(e) === clave) ?? null) : null
})
const mesVecino = (paso: number) => meses.value[indice.value + paso]?.mes ?? null

// Del más reciente al más antiguo, como se revisan.
const recientes = computed(() => [...meses.value].reverse())
const nombres = computed(
  () => new Map((reporte.value?.entidades ?? []).map((e) => [claveEntidad(e), nombreEntidad(e)])),
)
const delMes = computed(() =>
  (reporte.value?.cuotas ?? []).filter(
    (c) => !entidad.value || (c.entidad ?? OTRAS) === claveEntidad(entidad.value),
  ),
)
// Qué cuotas ver: todas, las que cobran o cobraron mora, las pagadas o las que faltan pagar.
const FILTROS = [
  { valor: 'todas', texto: 'Todas' },
  { valor: 'mora', texto: 'Con mora' },
  { valor: 'pagadas', texto: 'Pagadas' },
  { valor: 'por_pagar', texto: 'Por pagar' },
] as const
type Filtro = (typeof FILTROS)[number]['valor']
const filtro = ref<Filtro>('todas')
const pagada = (c: CuotaReporte) => c.estado === 'pagada' || c.estado === 'por_verificar'
const cuotas = computed(() =>
  delMes.value.filter((c) =>
    filtro.value === 'mora'
      ? conMora(c)
      : filtro.value === 'pagadas'
        ? pagada(c)
        : filtro.value === 'por_pagar'
          ? !pagada(c)
          : true,
  ),
)
// Otro mes u otra entidad: se vuelve a ver todo.
watch([mesElegido, entidad], () => (filtro.value = 'todas'))
const cuantas = (f: Filtro) =>
  f === 'todas'
    ? delMes.value.length
    : f === 'mora'
      ? delMes.value.filter(conMora).length
      : f === 'pagadas'
        ? delMes.value.filter(pagada).length
        : delMes.value.filter((c) => !pagada(c)).length
const suma = (campo: (c: CuotaReporte) => number) => cuotas.value.reduce((t, c) => t + campo(c), 0)
const totales = computed(() => ({
  original: suma((c) => Number(c.importe)),
  moraPagada: suma((c) => Number(c.mora)),
  moraPorPagar: suma((c) => Number(c.mora_pendiente) + Number(c.mora_hoy)),
  total: suma((c) => Number(c.total)),
  faltaHoy: suma((c) => (pagada(c) ? Number(c.mora_pendiente) : Number(c.total))),
}))

// Para quien usa lector de pantalla: qué muestra el gráfico después de cada elección.
const anuncio = computed(() => {
  if (!mesElegido.value) return ''
  if (!reporte.value) return `Cargando ${nombreMes(mesElegido.value)}`
  if (entidad.value)
    return `Mostrando las cuotas de ${nombreEntidad(entidad.value)} en ${nombreMes(mesElegido.value).toLowerCase()}`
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
      <div class="flex flex-col items-start gap-2 sm:items-end">
        <AccionesReporte
          v-if="actual"
          :mes="actual"
          solo-correo
          @sesion-terminada="sesionTerminada"
        />
        <p
          v-if="rango"
          class="inline-flex items-center gap-2 self-start rounded-full bg-white px-3.5 py-2 text-[12px] font-bold text-secundario ring-1 ring-borde sm:self-auto"
        >
          <BaseIcono nombre="calendario" class="size-4 text-acento" />
          Últimos 12 meses: {{ rango.toLowerCase() }}
        </p>
      </div>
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
      <section
        ref="grafico"
        class="scroll-mt-4 rounded-[16px] border border-borde bg-white p-5 sm:p-6"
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
        <div
          role="radiogroup"
          aria-label="Qué cuotas ver"
          class="flex flex-wrap gap-1.5 px-5 pb-3 sm:px-6"
        >
          <button
            v-for="f in FILTROS"
            :key="f.valor"
            type="button"
            role="radio"
            :aria-checked="filtro === f.valor"
            :disabled="!cuantas(f.valor)"
            class="inline-flex min-h-9 cursor-pointer items-center gap-1.5 rounded-full border px-3 text-[12px] font-bold transition-colors disabled:cursor-not-allowed disabled:opacity-40"
            :class="
              filtro === f.valor
                ? 'border-acento bg-acento text-white'
                : 'border-borde bg-white text-secundario enabled:hover:border-acento enabled:hover:text-acento'
            "
            @click="filtro = f.valor"
          >
            {{ f.texto }}
            <span class="tabular-nums opacity-80">{{ cuantas(f.valor) }}</span>
          </button>
        </div>
        <table class="w-full border-collapse text-left text-[13px]">
          <thead class="hidden bg-fondo text-[11px] text-secundario sm:table-header-group">
            <tr>
              <th scope="col" class="px-6 py-2.5 font-bold">Concepto</th>
              <th scope="col" class="px-3 py-2.5 font-bold">Vence</th>
              <th scope="col" class="px-3 py-2.5 text-right font-bold">Original</th>
              <th scope="col" class="px-3 py-2.5 text-right font-bold">Mora</th>
              <th scope="col" class="px-3 py-2.5 text-right font-bold">Total</th>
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
              <td
                class="order-5 text-[12px] tabular-nums sm:px-3 sm:py-3 sm:text-right sm:text-[13px]"
              >
                <span class="text-secundario sm:hidden">Sin mora: </span>
                {{ formatearSoles(c.importe) }}
              </td>
              <td class="order-6 text-right sm:px-3 sm:py-3">
                <span class="block font-bold tabular-nums" :class="moraDeCuota(c).tono">
                  {{ moraDeCuota(c).cifra }}
                </span>
                <small class="block text-[11px] text-secundario">
                  {{ moraDeCuota(c).detalle }}
                </small>
              </td>
              <td class="order-2 text-right font-extrabold tabular-nums sm:px-3 sm:py-3">
                {{ formatearSoles(c.total) }}
                <small class="block text-[11px] font-normal text-secundario">
                  {{ pagada(c) ? 'pagado' : 'a pagar hoy' }}
                </small>
              </td>
              <td class="order-4 justify-self-end sm:px-6 sm:py-3">
                <span
                  class="rounded-full px-2.5 py-1 text-[11px] font-bold whitespace-nowrap"
                  :class="ESTADOS_CUOTA[c.estado].clase"
                >
                  {{ ESTADOS_CUOTA[c.estado].texto }}
                </span>
                <small v-if="c.pagado_el" class="mt-1 block text-[11px] text-secundario">
                  el {{ formatearFecha(c.pagado_el) }}
                </small>
              </td>
            </tr>
            <tr v-if="!cuotas.length" class="block sm:table-row">
              <td
                colspan="6"
                class="block px-6 py-6 text-center text-[13px] text-secundario sm:table-cell"
              >
                No hay cuotas con este filtro.
              </td>
            </tr>
          </tbody>
        </table>
        <dl
          class="grid grid-cols-2 gap-x-6 gap-y-2 border-t border-borde bg-rosa-suave px-5 py-3 text-[12px] sm:grid-cols-5 sm:px-6"
        >
          <div>
            <dt class="text-secundario">
              {{ cuotas.length }} {{ cuotas.length === 1 ? 'cuota' : 'cuotas' }}, sin mora
            </dt>
            <dd class="font-extrabold tabular-nums">{{ formatearSoles(totales.original) }}</dd>
          </div>
          <div>
            <dt class="text-secundario">Mora pagada</dt>
            <dd class="font-extrabold tabular-nums">{{ formatearSoles(totales.moraPagada) }}</dd>
          </div>
          <div>
            <dt class="text-secundario">Mora por pagar</dt>
            <dd class="font-extrabold text-aviso tabular-nums">
              {{ formatearSoles(totales.moraPorPagar) }}
            </dd>
          </div>
          <div>
            <dt class="text-secundario">Total con mora</dt>
            <dd class="font-extrabold tabular-nums">{{ formatearSoles(totales.total) }}</dd>
          </div>
          <div>
            <dt class="text-secundario">Falta pagar hoy</dt>
            <dd class="font-extrabold text-error tabular-nums">
              {{ formatearSoles(totales.faltaHoy) }}
            </dd>
          </div>
        </dl>
      </section>
    </template>
  </section>
</template>
