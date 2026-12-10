<script setup lang="ts">
import { computed, onMounted, ref } from 'vue'
import { RouterLink, useRouter } from 'vue-router'

import { useSesionStore } from '@/features/acceso/stores/sesion'
import { nombreMes } from '@/features/calendario/fechas'
import CifraPanel from '@/features/panel/components/CifraPanel.vue'
import { formatearSoles } from '@/features/reglas/importes'
import { ErrorApi } from '@/shared/api/http'
import BaseAviso from '@/shared/components/BaseAviso.vue'
import BaseBoton from '@/shared/components/BaseBoton.vue'
import BaseIcono from '@/shared/components/BaseIcono.vue'

import { consultarSerie } from '../api/reportes'
import GraficoMensual from '../components/GraficoMensual.vue'
import { avance } from '../formato'
import type { SerieMensual } from '../types'

/** Reportes del gerente: el total de cada mes del último año y, desde cada mes, su detalle. */
const router = useRouter()
const sesion = useSesionStore()

const serie = ref<SerieMensual | null>(null)
const cargando = ref(false)
const fallo = ref(false)

const suma = (campo: 'total' | 'pagado' | 'por_pagar' | 'vencido') =>
  (serie.value?.meses ?? []).reduce((total, m) => total + Number(m[campo]), 0)
const conCuotas = computed(() => (serie.value?.meses ?? []).filter((m) => m.cuotas))
const promedio = computed(() =>
  conCuotas.value.length ? suma('total') / conCuotas.value.length : 0,
)
// Del más reciente al más antiguo, como se revisan.
const recientes = computed(() => [...(serie.value?.meses ?? [])].reverse())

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
    <header class="mb-6 sm:mb-8">
      <p class="text-[13px] font-bold text-secundario">Últimos 12 meses</p>
      <h1
        id="titulo-seccion"
        tabindex="-1"
        class="text-[26px] leading-tight font-extrabold tracking-[-0.03em] focus:outline-none sm:text-[32px]"
      >
        Tus deudas, mes a mes.
      </h1>
      <p class="mt-2 max-w-[62ch] text-[13px] text-secundario">
        Cada cuota cuenta en el mes en que vence. Elige un mes para ver sus cuotas, quién pagó cada
        una y descargar su reporte en PDF.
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
      <div class="grid grid-cols-2 gap-3 lg:grid-cols-4">
        <div v-for="n in 4" :key="n" class="h-[96px] rounded-[14px] border border-borde bg-white" />
      </div>
      <div class="h-[360px] rounded-[16px] border border-borde bg-white" />
    </div>

    <template v-else>
      <div class="grid grid-cols-2 gap-3 lg:grid-cols-4">
        <CifraPanel
          etiqueta="Total del año"
          :valor="formatearSoles(suma('total'))"
          :detalle="`${conCuotas.length} meses con cuotas`"
        />
        <CifraPanel etiqueta="Pagado" :valor="formatearSoles(suma('pagado'))" />
        <CifraPanel
          etiqueta="Por pagar"
          :valor="formatearSoles(suma('por_pagar'))"
          :detalle="suma('vencido') ? `${formatearSoles(suma('vencido'))} vencido` : 'Nada vencido'"
          :atencion="suma('vencido') > 0"
          :destino="{ name: 'pagos-por-completar' }"
        />
        <CifraPanel
          etiqueta="Promedio mensual"
          :valor="formatearSoles(promedio)"
          detalle="De los meses con cuotas"
        />
      </div>

      <section
        class="mt-6 rounded-[16px] border border-borde bg-white p-5 sm:p-6"
        aria-labelledby="titulo-grafico"
      >
        <div class="mb-5 flex flex-wrap items-end justify-between gap-2">
          <div>
            <h2 id="titulo-grafico" class="text-[17px] font-extrabold tracking-[-0.02em]">
              Total de deudas por mes
            </h2>
            <p class="text-[12px] text-secundario">Toca una barra para ver el detalle del mes.</p>
          </div>
        </div>
        <GraficoMensual :meses="serie.meses" :hoy="serie.hoy" />
      </section>

      <section class="mt-8" aria-labelledby="titulo-meses">
        <h2 id="titulo-meses" class="mb-2.5 text-[12px] font-bold text-secundario">
          Cada mes · {{ recientes.length }}
        </h2>
        <ul
          class="divide-y divide-borde overflow-hidden rounded-[14px] border border-borde bg-white"
        >
          <li v-for="m in recientes" :key="m.mes">
            <RouterLink
              :to="{ name: 'reporte-mes', params: { mes: m.mes } }"
              class="group flex items-center gap-4 px-4 py-3.5 transition-colors hover:bg-rosa-suave focus-visible:bg-rosa-suave focus-visible:outline-none"
            >
              <span class="min-w-0 flex-1">
                <strong class="block text-[14px] font-extrabold">{{ nombreMes(m.mes) }}</strong>
                <small class="text-[12px] text-secundario">
                  {{ m.cuotas }} cuota{{ m.cuotas === 1 ? '' : 's' }}
                  <template v-if="m.cuotas"> · {{ avance(m) }} % pagado</template>
                  <span v-if="Number(m.vencido)" class="font-bold text-error">
                    · {{ formatearSoles(m.vencido) }} vencido
                  </span>
                </small>
                <span
                  v-if="m.cuotas"
                  aria-hidden="true"
                  class="mt-2 block h-1.5 max-w-[220px] overflow-hidden rounded-full bg-fondo"
                >
                  <span
                    class="block h-full rounded-full bg-exito"
                    :style="{ width: `${avance(m)}%` }"
                  />
                </span>
              </span>
              <strong class="text-[15px] font-extrabold tabular-nums">
                {{ formatearSoles(m.total) }}
              </strong>
              <BaseIcono
                nombre="derecha"
                class="size-4 text-acento transition-transform group-hover:translate-x-0.5 motion-reduce:transition-none"
              />
            </RouterLink>
          </li>
        </ul>
      </section>
    </template>
  </section>
</template>
