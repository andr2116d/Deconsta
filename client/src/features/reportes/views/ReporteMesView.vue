<script setup lang="ts">
import { computed, ref, useId, watch } from 'vue'
import { RouterLink, useRoute, useRouter } from 'vue-router'

import { useSesionStore } from '@/features/acceso/stores/sesion'
import { esMes, mesDe, nombreMes, sumarMeses } from '@/features/calendario/fechas'
import { formatearFecha } from '@/features/deudas/catalogo'
import { formatearSoles } from '@/features/reglas/importes'
import { ErrorApi } from '@/shared/api/http'
import BaseAviso from '@/shared/components/BaseAviso.vue'
import BaseBoton from '@/shared/components/BaseBoton.vue'
import BaseIcono from '@/shared/components/BaseIcono.vue'

import { consultarMes } from '../api/reportes'
import AccionesReporte from '../components/AccionesReporte.vue'
import BarrasEstado from '../components/BarrasEstado.vue'
import { ESTADOS_CUOTA, OTRAS, avance, claveEntidad, nombreEntidad } from '../formato'
import type { CuotaReporte, EstadoCuotaReporte, ReporteMes } from '../types'

/**
 * Detalle de un mes: su estado en barras y cada cuota con quién la cobra, con buscador y filtro
 * por estado; desde aquí se cambia de mes y se descarga o envía el PDF.
 */
const route = useRoute()
const router = useRouter()
const sesion = useSesionStore()

const mes = computed(() => String(route.params.mes ?? ''))
const reporte = ref<ReporteMes | null>(null)
const cargando = ref(false)
const fallo = ref<'conexion' | 'mes' | null>(null)
const busqueda = ref('')
const filtro = ref<EstadoCuotaReporte | 'todas'>('todas')
const idMes = useId()
const idBusqueda = useId()

const resumen = computed(() => reporte.value?.resumen)
const anterior = computed(() => sumarMeses(mes.value, -1))
const siguiente = computed(() => sumarMeses(mes.value, 1))
const actual = computed(() => (reporte.value ? mesDe(reporte.value.hoy) : ''))
// Hasta el mes en curso: lo de más adelante aún no tiene reporte que revisar.
const haySiguiente = computed(() => !!reporte.value && siguiente.value <= actual.value)
/** Los doce meses que terminan en el actual, del más reciente al más antiguo. */
const opciones = computed(() => {
  if (!actual.value) return esMes(mes.value) ? [mes.value] : []
  const lista = Array.from({ length: 12 }, (_, i) => sumarMeses(actual.value, -i))
  return lista.includes(mes.value) ? lista : [mes.value, ...lista]
})

const ORDEN: EstadoCuotaReporte[] = ['vencida', 'pendiente', 'por_verificar', 'pagada']
const sumaDe = (estado: EstadoCuotaReporte) =>
  (reporte.value?.cuotas ?? [])
    .filter((c) => c.estado === estado)
    .reduce((t, c) => t + Number(c.importe), 0)
const cuentaDe = (estado: EstadoCuotaReporte | 'todas') =>
  (reporte.value?.cuotas ?? []).filter((c) => estado === 'todas' || c.estado === estado).length

const partes = computed(() => [
  { clave: 'pagada', etiqueta: 'Pagado', importe: sumaDe('pagada'), color: 'bg-exito' },
  {
    clave: 'por_verificar',
    etiqueta: 'Por verificar',
    importe: sumaDe('por_verificar'),
    color: 'bg-aviso',
  },
  {
    clave: 'pendiente',
    etiqueta: 'Aún no vence',
    importe: sumaDe('pendiente'),
    color: 'bg-acento/40',
  },
  { clave: 'vencida', etiqueta: 'Vencido', importe: sumaDe('vencida'), color: 'bg-error' },
])

const nombres = computed(
  () => new Map((reporte.value?.entidades ?? []).map((e) => [claveEntidad(e), nombreEntidad(e)])),
)
const entidadDe = (c: CuotaReporte) => nombres.value.get(c.entidad ?? OTRAS) ?? 'Otras entidades'

const normal = (texto: string) => texto.normalize('NFD').replace(/[̀-ͯ]/g, '').toLowerCase()
const visibles = computed<CuotaReporte[]>(() => {
  const termino = normal(busqueda.value.trim())
  return (reporte.value?.cuotas ?? []).filter(
    (c) =>
      (filtro.value === 'todas' || c.estado === filtro.value) &&
      (!termino || normal(`${c.concepto} ${entidadDe(c)} ${c.categoria ?? ''}`).includes(termino)),
  )
})
const totalVisible = computed(() => visibles.value.reduce((t, c) => t + Number(c.importe), 0))

function noAutenticado(error: unknown) {
  if (error instanceof ErrorApi && error.codigo === 'NO_AUTENTICADO') {
    sesionTerminada()
    return true
  }
  return false
}

function sesionTerminada() {
  sesion.olvidar()
  void router.replace({ name: 'inicio-sesion' })
}

function irA(destino: string) {
  if (destino && destino !== mes.value) {
    void router.push({ name: 'reporte-mes', params: { mes: destino } })
  }
}

async function cargar() {
  busqueda.value = ''
  filtro.value = 'todas'
  if (!esMes(mes.value)) {
    reporte.value = null
    fallo.value = 'mes'
    return
  }
  cargando.value = true
  fallo.value = null
  try {
    reporte.value = await consultarMes(mes.value)
  } catch (error) {
    if (noAutenticado(error)) return
    reporte.value = null
    fallo.value =
      error instanceof ErrorApi && error.codigo === 'DATOS_INVALIDOS' ? 'mes' : 'conexion'
  } finally {
    cargando.value = false
  }
}

watch(mes, cargar, { immediate: true })
</script>

<template>
  <section aria-labelledby="titulo-seccion">
    <nav aria-label="Ruta" class="mb-4 text-[12px] font-bold text-secundario">
      <ol class="flex items-center gap-1.5">
        <li>
          <RouterLink :to="{ name: 'reportes' }" class="hover:text-acento hover:underline">
            Reportes
          </RouterLink>
        </li>
        <li aria-hidden="true"><BaseIcono nombre="derecha" class="size-3.5" /></li>
        <li aria-current="page" class="text-tinta">
          {{ esMes(mes) ? nombreMes(mes) : 'Mes no válido' }}
        </li>
      </ol>
    </nav>

    <header class="mb-6 flex flex-col gap-4 lg:flex-row lg:items-end lg:justify-between">
      <div class="flex items-center gap-4">
        <RouterLink
          :to="{ name: 'reportes' }"
          aria-label="Volver a todos los meses"
          class="grid size-12 shrink-0 place-items-center rounded-full bg-white text-acento ring-1 ring-borde transition-colors hover:bg-acento-suave"
        >
          <BaseIcono nombre="izquierda" class="size-5" />
        </RouterLink>
        <div>
          <h1
            id="titulo-seccion"
            tabindex="-1"
            class="text-[26px] leading-tight font-extrabold tracking-[-0.03em] focus:outline-none sm:text-[32px]"
          >
            {{ esMes(mes) ? nombreMes(mes) : 'Mes no válido' }}
          </h1>
          <p class="text-[13px] text-secundario">
            Las cuotas que vencen en el mes, con su estado y quién las pagó.
          </p>
        </div>
      </div>

      <div v-if="esMes(mes)" class="flex flex-wrap items-center gap-2">
        <div class="flex items-center gap-1">
          <RouterLink
            :to="{ name: 'reporte-mes', params: { mes: anterior } }"
            :aria-label="`Ver ${nombreMes(anterior)}`"
            class="grid size-11 place-items-center rounded-[9px] border border-borde bg-white text-secundario transition-colors hover:border-acento hover:text-acento"
          >
            <BaseIcono nombre="izquierda" class="size-4" />
          </RouterLink>
          <label
            :for="idMes"
            class="flex min-h-11 items-center gap-2 rounded-[9px] border border-borde bg-white pl-3 text-[13px] focus-within:border-acento"
          >
            <BaseIcono nombre="calendario" class="size-4 text-acento" />
            <span class="font-bold text-secundario">Mes</span>
            <select
              :id="idMes"
              :value="mes"
              class="min-h-11 cursor-pointer rounded-r-[9px] bg-transparent pr-3 font-bold outline-none"
              @change="irA(($event.target as HTMLSelectElement).value)"
            >
              <option v-for="m in opciones" :key="m" :value="m">{{ nombreMes(m) }}</option>
            </select>
          </label>
          <RouterLink
            v-if="haySiguiente"
            :to="{ name: 'reporte-mes', params: { mes: siguiente } }"
            :aria-label="`Ver ${nombreMes(siguiente)}`"
            class="grid size-11 place-items-center rounded-[9px] border border-borde bg-white text-secundario transition-colors hover:border-acento hover:text-acento"
          >
            <BaseIcono nombre="derecha" class="size-4" />
          </RouterLink>
        </div>
        <AccionesReporte v-if="reporte" :mes="mes" @sesion-terminada="sesionTerminada" />
      </div>
    </header>

    <div v-if="fallo === 'mes'" class="flex flex-col items-start gap-3">
      <BaseAviso tono="aviso" titulo="Ese mes no tiene reporte" class="w-full">
        Elige un mes del último año desde la lista de reportes.
      </BaseAviso>
    </div>

    <div v-else-if="fallo" class="flex flex-col items-start gap-3">
      <BaseAviso tono="error" titulo="No pudimos cargar el reporte" class="w-full">
        Revisa tu conexión y vuelve a intentarlo.
      </BaseAviso>
      <BaseBoton variante="secundario" :cargando="cargando" @click="cargar">
        Volver a intentar
      </BaseBoton>
    </div>

    <div
      v-else-if="!reporte || !resumen"
      aria-hidden="true"
      class="flex flex-col gap-4 motion-safe:animate-pulse"
    >
      <div class="h-[220px] rounded-[16px] border border-borde bg-white" />
      <div class="h-[280px] rounded-[16px] border border-borde bg-white" />
    </div>

    <template v-else>
      <section
        aria-labelledby="titulo-estado"
        class="grid gap-6 rounded-[16px] border border-borde bg-white p-5 sm:p-6 lg:grid-cols-[minmax(0,1fr)_minmax(0,1fr)] lg:items-center"
      >
        <div>
          <h2 id="titulo-estado" class="mb-4 flex items-center gap-2 text-[15px] font-extrabold">
            <BaseIcono nombre="grafico" class="size-4 text-acento" />
            Estado del mes
          </h2>
          <BarrasEstado
            :partes="partes"
            :titulo="`De ${formatearSoles(resumen.total)} del mes, ${avance(resumen)}% pagado`"
          />
        </div>
        <dl class="grid grid-cols-2 gap-3">
          <div class="rounded-[12px] bg-fondo p-4">
            <dt class="text-[12px] font-bold text-secundario">Total del mes</dt>
            <dd class="mt-1 text-[20px] font-extrabold">{{ formatearSoles(resumen.total) }}</dd>
            <dd class="text-[11px] text-secundario">
              {{ resumen.cuotas }} {{ resumen.cuotas === 1 ? 'cuota' : 'cuotas' }}
            </dd>
          </div>
          <div class="rounded-[12px] bg-fondo p-4">
            <dt class="text-[12px] font-bold text-secundario">Pagado</dt>
            <dd class="mt-1 text-[20px] font-extrabold">{{ avance(resumen) }}%</dd>
            <dd class="text-[11px] text-secundario">
              {{ resumen.cuotas_pagadas }} de {{ resumen.cuotas }} cuotas
            </dd>
          </div>
          <div class="rounded-[12px] bg-fondo p-4">
            <dt class="text-[12px] font-bold text-secundario">Falta pagar</dt>
            <dd class="mt-1 text-[20px] font-extrabold">
              {{ formatearSoles(resumen.por_pagar) }}
            </dd>
            <dd class="text-[11px] text-secundario">
              {{ resumen.cuotas - resumen.cuotas_pagadas }} cuotas
            </dd>
          </div>
          <div
            class="rounded-[12px] p-4"
            :class="Number(resumen.vencido) ? 'bg-error-fondo text-error' : 'bg-fondo'"
          >
            <dt
              class="text-[12px] font-bold"
              :class="Number(resumen.vencido) ? '' : 'text-secundario'"
            >
              Vencido
            </dt>
            <dd class="mt-1 text-[20px] font-extrabold">{{ formatearSoles(resumen.vencido) }}</dd>
            <dd class="text-[11px]" :class="Number(resumen.vencido) ? '' : 'text-secundario'">
              Sin pagar y con la fecha pasada
            </dd>
          </div>
          <div
            v-if="Number(resumen.mora ?? 0) || Number(resumen.mora_pendiente ?? 0)"
            class="col-span-2 rounded-[12px] bg-aviso-fondo p-4 text-aviso"
          >
            <dt class="text-[12px] font-bold">Mora por pagar tarde</dt>
            <dd class="mt-1 text-[20px] font-extrabold">
              {{ formatearSoles(resumen.mora ?? '0') }}
            </dd>
            <dd class="text-[11px]">
              Lo que se pagó de más por el atraso<template v-if="Number(resumen.mora_pendiente)"
                >; faltan {{ formatearSoles(resumen.mora_pendiente!) }}</template
              >.
            </dd>
          </div>
        </dl>
      </section>

      <div
        v-if="!reporte.cuotas.length"
        class="mt-4 flex flex-col items-center rounded-[16px] border border-dashed border-borde bg-white px-6 py-12 text-center"
      >
        <span
          aria-hidden="true"
          class="grid size-14 place-items-center rounded-[16px] bg-acento-suave text-acento"
        >
          <BaseIcono nombre="grafico" class="size-6" />
        </span>
        <p class="mt-5 text-[18px] font-extrabold">Sin cuotas en este mes.</p>
        <p class="mt-2 max-w-[44ch] text-[13px] text-secundario">
          Ninguna deuda registrada vence en {{ nombreMes(mes).toLowerCase() }}.
        </p>
      </div>

      <section
        v-else
        class="mt-4 overflow-hidden rounded-[16px] border border-borde bg-white"
        aria-labelledby="titulo-cuotas"
      >
        <div
          class="flex flex-col gap-3 px-5 pt-5 pb-3 sm:px-6 lg:flex-row lg:items-center lg:justify-between"
        >
          <h2 id="titulo-cuotas" class="flex items-center gap-2 text-[15px] font-extrabold">
            <BaseIcono nombre="lista" class="size-4 text-acento" />
            Cuotas del mes
          </h2>
          <label
            :for="idBusqueda"
            class="flex min-h-11 items-center gap-2 rounded-[9px] border border-control bg-white px-3 focus-within:border-acento lg:w-[300px]"
          >
            <BaseIcono nombre="buscar" class="size-4 text-secundario" />
            <span class="sr-only">Buscar por concepto, entidad o categoría</span>
            <input
              :id="idBusqueda"
              v-model="busqueda"
              type="search"
              placeholder="Buscar por concepto, entidad o categoría"
              class="min-w-0 flex-1 bg-transparent text-[13px] outline-none"
            />
          </label>
        </div>
        <div
          role="group"
          aria-label="Filtrar por estado"
          class="flex gap-2 overflow-x-auto px-5 pb-3 sm:px-6"
        >
          <button
            v-for="e in ['todas', ...ORDEN] as const"
            :key="e"
            type="button"
            :aria-pressed="filtro === e"
            class="inline-flex min-h-9 shrink-0 items-center gap-1.5 rounded-full border px-3 text-[12px] font-bold transition-colors"
            :class="
              filtro === e
                ? 'border-acento bg-acento text-white'
                : 'border-borde bg-white text-secundario hover:border-acento hover:text-acento'
            "
            @click="filtro = e"
          >
            {{ e === 'todas' ? 'Todas' : ESTADOS_CUOTA[e].texto }}
            <span
              class="rounded-full px-1.5 text-[11px]"
              :class="filtro === e ? 'bg-white/20' : 'bg-fondo'"
            >
              {{ cuentaDe(e) }}
            </span>
          </button>
        </div>

        <table class="w-full border-collapse text-left text-[13px]">
          <thead class="hidden bg-fondo text-[11px] text-secundario sm:table-header-group">
            <tr>
              <th scope="col" class="px-6 py-2.5 font-bold">Concepto</th>
              <th scope="col" class="px-3 py-2.5 font-bold">Vence</th>
              <th scope="col" class="px-3 py-2.5 text-right font-bold">Importe</th>
              <th scope="col" class="px-3 py-2.5 font-bold">Estado</th>
              <th scope="col" class="px-6 py-2.5 font-bold">Pagado el / por</th>
            </tr>
          </thead>
          <tbody class="divide-y divide-borde">
            <tr
              v-for="c in visibles"
              :key="`${c.deuda_id}-${c.cuota}`"
              class="grid grid-cols-[1fr_auto] gap-x-3 gap-y-1 px-5 py-3 sm:table-row sm:p-0"
            >
              <td class="order-1 min-w-0 sm:px-6 sm:py-3">
                <strong class="block truncate font-bold">{{ c.concepto }}</strong>
                <small class="text-[11px] text-secundario">
                  {{ entidadDe(c) }}, {{ (c.categoria ?? 'sin categoría').toLowerCase() }}
                  <template v-if="c.cuotas > 1">, cuota {{ c.cuota }} de {{ c.cuotas }}</template>
                </small>
              </td>
              <td class="order-3 text-[12px] text-secundario sm:px-3 sm:py-3 sm:text-[13px]">
                <span class="sm:hidden">Vence el </span>{{ formatearFecha(c.vence_el) }}
              </td>
              <td class="order-2 text-right font-extrabold tabular-nums sm:px-3 sm:py-3">
                {{ formatearSoles(c.importe) }}
              </td>
              <td class="order-4 justify-self-end sm:px-3 sm:py-3">
                <span
                  class="rounded-full px-2.5 py-1 text-[11px] font-bold whitespace-nowrap"
                  :class="ESTADOS_CUOTA[c.estado].clase"
                >
                  {{ ESTADOS_CUOTA[c.estado].texto }}
                </span>
              </td>
              <td
                class="order-5 col-span-2 text-[12px] text-secundario sm:px-6 sm:py-3"
                :class="c.pagado_el ? '' : 'hidden sm:table-cell'"
              >
                <template v-if="c.pagado_el">
                  {{ formatearFecha(c.pagado_el) }}, por
                  {{ c.pagado_por ?? 'una cuenta eliminada' }}
                </template>
                <template v-else>—</template>
              </td>
            </tr>
            <tr v-if="!visibles.length">
              <td colspan="5" class="px-6 py-8 text-center text-[13px] text-secundario">
                Ninguna cuota coincide con la búsqueda o el filtro.
              </td>
            </tr>
          </tbody>
        </table>
        <p
          class="flex flex-wrap items-center justify-between gap-2 border-t border-borde bg-rosa-suave px-5 py-3 text-[13px] sm:px-6"
        >
          <span class="text-secundario">
            Mostrando {{ visibles.length }} de {{ reporte.cuotas.length }} cuotas
          </span>
          <strong class="font-extrabold tabular-nums">{{ formatearSoles(totalVisible) }}</strong>
        </p>
      </section>
      <p class="mt-3 text-[12px] text-secundario">
        Cada cuota cuenta en el mes en que vence. «Por verificar»: su pago espera tu verificación.
      </p>
    </template>
  </section>
</template>
