<script setup lang="ts">
import { computed, onMounted, ref } from 'vue'
import { RouterLink, useRouter } from 'vue-router'

import { useSesionStore } from '@/features/acceso/stores/sesion'
import { mesDe, nombreMes } from '@/features/calendario/fechas'
import { formatearSoles } from '@/features/reglas/importes'
import { ErrorApi } from '@/shared/api/http'
import BaseAviso from '@/shared/components/BaseAviso.vue'
import BaseBoton from '@/shared/components/BaseBoton.vue'
import BaseIcono from '@/shared/components/BaseIcono.vue'

import { consultarSerie } from '../api/reportes'
import DonaEstado from '../components/DonaEstado.vue'
import GraficoMensual from '../components/GraficoMensual.vue'
import { avance, pendiente } from '../formato'
import type { ResumenMes, SerieMensual } from '../types'

/**
 * Reportes del gerente, primer nivel: el estado del último año en una dona, el total de cada mes
 * en barras y una tabla con cada mes. Cada barra y cada fila llevan al detalle de su mes.
 */
const router = useRouter()
const sesion = useSesionStore()

const serie = ref<SerieMensual | null>(null)
const cargando = ref(false)
const fallo = ref(false)

const meses = computed(() => serie.value?.meses ?? [])
const suma = (campo: 'total' | 'pagado' | 'por_pagar' | 'vencido') =>
  meses.value.reduce((total, m) => total + Number(m[campo]), 0)
const conCuotas = computed(() => meses.value.filter((m) => m.cuotas))
const promedio = computed(() =>
  conCuotas.value.length ? suma('total') / conCuotas.value.length : 0,
)
const conVencido = computed(() => meses.value.filter((m) => Number(m.vencido)).length)
const partes = computed(() => [
  { clave: 'pagado', etiqueta: 'Pagado', importe: suma('pagado'), color: 'text-exito' },
  {
    clave: 'a-tiempo',
    etiqueta: 'Por pagar a tiempo',
    importe: meses.value.reduce((t, m) => t + pendiente(m), 0),
    color: 'text-acento/40',
  },
  { clave: 'vencido', etiqueta: 'Vencido', importe: suma('vencido'), color: 'text-error' },
])
// Del más reciente al más antiguo, como se revisan.
const recientes = computed(() => [...meses.value].reverse())
const actual = computed(() => (serie.value ? mesDe(serie.value.hoy) : ''))
const rango = computed(() => {
  const primero = meses.value[0]
  const ultimo = meses.value[meses.value.length - 1]
  return primero && ultimo ? `${nombreMes(primero.mes)} a ${nombreMes(ultimo.mes)}` : ''
})

const abrir = (m: ResumenMes) => router.push({ name: 'reporte-mes', params: { mes: m.mes } })

async function cargar() {
  cargando.value = true
  fallo.value = false
  try {
    serie.value = await consultarSerie()
  } catch (error) {
    if (error instanceof ErrorApi && error.codigo === 'NO_AUTENTICADO') {
      sesion.olvidar()
      void router.replace({ name: 'inicio-sesion' })
      return
    }
    fallo.value = true
  } finally {
    cargando.value = false
  }
}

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
            El total de tus deudas de cada mes y cómo van. Elige un mes para ver su detalle, quién
            pagó cada cuota, y descargarlo o enviarlo en PDF.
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
          <h2 id="titulo-estado" class="mb-4 flex items-center gap-2 text-[15px] font-extrabold">
            <BaseIcono nombre="grafico" class="size-4 text-acento" />
            Estado del año
          </h2>
          <DonaEstado
            :partes="partes"
            :titulo="`Del total del año, ${formatearSoles(suma('pagado'))} pagado y ${formatearSoles(suma('vencido'))} vencido`"
          />
        </section>
        <dl class="grid grid-cols-2 gap-3 lg:grid-cols-1">
          <div class="rounded-[14px] border border-borde bg-white p-4">
            <dt class="text-[12px] font-bold text-secundario">Total del año</dt>
            <dd class="mt-1 text-[22px] leading-none font-extrabold tracking-[-0.02em]">
              {{ formatearSoles(suma('total')) }}
            </dd>
            <dd class="mt-1 text-[11px] text-secundario">
              {{ conCuotas.length }} {{ conCuotas.length === 1 ? 'mes' : 'meses' }} con cuotas
            </dd>
          </div>
          <div class="rounded-[14px] border border-borde bg-white p-4">
            <dt class="text-[12px] font-bold text-secundario">Promedio mensual</dt>
            <dd class="mt-1 text-[22px] leading-none font-extrabold tracking-[-0.02em]">
              {{ formatearSoles(promedio) }}
            </dd>
            <dd class="mt-1 text-[11px] text-secundario">De los meses con cuotas</dd>
          </div>
          <div
            class="col-span-2 rounded-[14px] border p-4 lg:col-span-1"
            :class="conVencido ? 'border-error/40 bg-error-fondo' : 'border-borde bg-white'"
          >
            <dt
              class="text-[12px] font-bold"
              :class="conVencido ? 'text-error' : 'text-secundario'"
            >
              Vencido sin pagar
            </dt>
            <dd
              class="mt-1 text-[22px] leading-none font-extrabold tracking-[-0.02em]"
              :class="conVencido ? 'text-error' : ''"
            >
              {{ formatearSoles(suma('vencido')) }}
            </dd>
            <dd class="mt-1 text-[11px]" :class="conVencido ? 'text-error' : 'text-secundario'">
              {{
                conVencido
                  ? `En ${conVencido} ${conVencido === 1 ? 'mes' : 'meses'}`
                  : 'Nada vencido en el año'
              }}
            </dd>
          </div>
        </dl>
      </div>

      <section
        class="mt-4 rounded-[16px] border border-borde bg-white p-5 sm:p-6"
        aria-labelledby="titulo-grafico"
      >
        <div class="mb-5">
          <h2
            id="titulo-grafico"
            class="flex items-center gap-2 text-[15px] font-extrabold tracking-[-0.01em]"
          >
            <BaseIcono nombre="calendario" class="size-4 text-acento" />
            Total de deudas por mes
          </h2>
          <p class="text-[12px] text-secundario">
            Pasa el cursor sobre una barra para ver sus cifras; tócala para ver el detalle del mes.
          </p>
        </div>
        <GraficoMensual :meses="serie.meses" :hoy="serie.hoy" />
      </section>

      <section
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
              @click="abrir(m)"
            >
              <td class="sm:px-6 sm:py-3">
                <RouterLink
                  :to="{ name: 'reporte-mes', params: { mes: m.mes } }"
                  class="font-extrabold focus-visible:outline-2"
                  @click.stop
                >
                  {{ nombreMes(m.mes) }}
                </RouterLink>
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
    </template>
  </section>
</template>
