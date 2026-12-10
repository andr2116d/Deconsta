<script setup lang="ts">
import { computed, ref, watch } from 'vue'
import { RouterLink, useRoute, useRouter } from 'vue-router'

import { useSesionStore } from '@/features/acceso/stores/sesion'
import { esMes, mesDe, nombreMes, sumarMeses } from '@/features/calendario/fechas'
import { formatearFecha } from '@/features/deudas/catalogo'
import CifraPanel from '@/features/panel/components/CifraPanel.vue'
import { formatearSoles } from '@/features/reglas/importes'
import { ErrorApi } from '@/shared/api/http'
import BaseAviso from '@/shared/components/BaseAviso.vue'
import BaseBoton from '@/shared/components/BaseBoton.vue'
import BaseIcono from '@/shared/components/BaseIcono.vue'

import { consultarMes, descargarPdf } from '../api/reportes'
import { ESTADOS_CUOTA, avance } from '../formato'
import type { ReporteMes } from '../types'

/** Segundo nivel de los reportes: las cuotas de un mes, con su estado, y su PDF. */
const route = useRoute()
const router = useRouter()
const sesion = useSesionStore()

const mes = computed(() => String(route.params.mes ?? ''))
const reporte = ref<ReporteMes | null>(null)
const cargando = ref(false)
const fallo = ref<'conexion' | 'mes' | null>(null)
const descargando = ref(false)
const falloDescarga = ref(false)

const resumen = computed(() => reporte.value?.resumen)
const anterior = computed(() => sumarMeses(mes.value, -1))
const siguiente = computed(() => sumarMeses(mes.value, 1))
// Hasta el mes en curso: lo de más adelante aún no tiene reporte que revisar.
const haySiguiente = computed(() => !!reporte.value && siguiente.value <= mesDe(reporte.value.hoy))

function noAutenticado(error: unknown) {
  if (error instanceof ErrorApi && error.codigo === 'NO_AUTENTICADO') {
    sesion.olvidar()
    void router.replace({ name: 'inicio-sesion' })
    return true
  }
  return false
}

async function cargar() {
  falloDescarga.value = false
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

async function descargar() {
  descargando.value = true
  falloDescarga.value = false
  try {
    const archivo = await descargarPdf(mes.value)
    const enlace = document.createElement('a')
    enlace.href = URL.createObjectURL(archivo)
    enlace.download = `deconsta-reporte-${mes.value}.pdf`
    enlace.click()
    URL.revokeObjectURL(enlace.href)
  } catch (error) {
    if (!noAutenticado(error)) falloDescarga.value = true
  } finally {
    descargando.value = false
  }
}

watch(mes, cargar, { immediate: true })
</script>

<template>
  <section aria-labelledby="titulo-seccion">
    <RouterLink
      :to="{ name: 'reportes' }"
      class="mb-4 inline-flex items-center gap-1 text-[13px] font-bold text-acento hover:underline"
    >
      <BaseIcono nombre="izquierda" class="size-4" />
      Todos los meses
    </RouterLink>

    <header class="mb-6 flex flex-col gap-4 sm:mb-8 sm:flex-row sm:items-end sm:justify-between">
      <div>
        <p class="text-[13px] font-bold text-secundario">Reporte mensual</p>
        <h1
          id="titulo-seccion"
          tabindex="-1"
          class="text-[26px] leading-tight font-extrabold tracking-[-0.03em] focus:outline-none sm:text-[32px]"
        >
          {{ esMes(mes) ? nombreMes(mes) : 'Mes no válido' }}
        </h1>
      </div>
      <div v-if="esMes(mes)" class="flex flex-wrap items-center gap-2">
        <nav aria-label="Otros meses" class="flex gap-1">
          <RouterLink
            :to="{ name: 'reporte-mes', params: { mes: anterior } }"
            :aria-label="`Ver ${nombreMes(anterior)}`"
            class="grid size-11 place-items-center rounded-[9px] border border-borde bg-white text-secundario transition-colors hover:border-acento hover:text-acento"
          >
            <BaseIcono nombre="izquierda" class="size-4" />
          </RouterLink>
          <RouterLink
            v-if="haySiguiente"
            :to="{ name: 'reporte-mes', params: { mes: siguiente } }"
            :aria-label="`Ver ${nombreMes(siguiente)}`"
            class="grid size-11 place-items-center rounded-[9px] border border-borde bg-white text-secundario transition-colors hover:border-acento hover:text-acento"
          >
            <BaseIcono nombre="derecha" class="size-4" />
          </RouterLink>
        </nav>
        <BaseBoton :cargando="descargando" :deshabilitado="!reporte" @click="descargar">
          <BaseIcono nombre="descarga" class="size-4" />
          Descargar PDF
        </BaseBoton>
      </div>
    </header>

    <BaseAviso v-if="falloDescarga" tono="error" titulo="No pudimos preparar el PDF" class="mb-6">
      Revisa tu conexión y vuelve a intentarlo en un momento.
    </BaseAviso>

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
      <div class="grid grid-cols-2 gap-3 lg:grid-cols-4">
        <div v-for="n in 4" :key="n" class="h-[96px] rounded-[14px] border border-borde bg-white" />
      </div>
      <div class="h-[280px] rounded-[16px] border border-borde bg-white" />
    </div>

    <template v-else>
      <div class="grid grid-cols-2 gap-3 lg:grid-cols-4">
        <CifraPanel
          etiqueta="Total del mes"
          :valor="formatearSoles(resumen.total)"
          :detalle="`${resumen.cuotas} cuota${resumen.cuotas === 1 ? '' : 's'}`"
        />
        <CifraPanel
          etiqueta="Pagado"
          :valor="formatearSoles(resumen.pagado)"
          :detalle="`${resumen.cuotas_pagadas} de ${resumen.cuotas} cuotas`"
        />
        <CifraPanel
          etiqueta="Por pagar"
          :valor="formatearSoles(resumen.por_pagar)"
          :detalle="`${resumen.cuotas - resumen.cuotas_pagadas} cuotas`"
        />
        <CifraPanel
          etiqueta="Vencido"
          :valor="formatearSoles(resumen.vencido)"
          detalle="Sin pagar y con la fecha pasada"
          :atencion="Number(resumen.vencido) > 0"
        />
      </div>

      <div v-if="resumen.cuotas" class="mt-5">
        <div
          class="h-2 overflow-hidden rounded-full bg-white ring-1 ring-borde"
          role="progressbar"
          aria-label="Pagado del mes"
          :aria-valuenow="avance(resumen)"
          aria-valuemin="0"
          aria-valuemax="100"
        >
          <span
            class="block h-full rounded-full bg-exito"
            :style="{ width: `${avance(resumen)}%` }"
          />
        </div>
        <p class="mt-1.5 text-right text-[12px] font-bold text-secundario">
          {{ avance(resumen) }} % del mes pagado
        </p>
      </div>

      <div
        v-if="!reporte.cuotas.length"
        class="mt-6 flex flex-col items-center rounded-[14px] border border-dashed border-borde bg-white px-6 py-12 text-center"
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

      <section v-else class="mt-6" aria-labelledby="titulo-cuotas">
        <h2 id="titulo-cuotas" class="mb-2.5 text-[12px] font-bold text-secundario">
          Cuotas del mes · {{ reporte.cuotas.length }}
        </h2>
        <div class="overflow-hidden rounded-[14px] border border-borde bg-white">
          <table class="w-full border-collapse text-left text-[13px]">
            <thead
              class="hidden bg-fondo text-[11px] font-bold text-secundario sm:table-header-group"
            >
              <tr>
                <th scope="col" class="px-4 py-2.5 font-bold">Vence</th>
                <th scope="col" class="px-4 py-2.5 font-bold">Concepto</th>
                <th scope="col" class="px-4 py-2.5 text-right font-bold">Importe</th>
                <th scope="col" class="px-4 py-2.5 font-bold">Estado</th>
                <th scope="col" class="px-4 py-2.5 font-bold">Pagado el / por</th>
              </tr>
            </thead>
            <tbody class="divide-y divide-borde">
              <tr
                v-for="c in reporte.cuotas"
                :key="`${c.deuda_id}-${c.cuota}`"
                class="grid grid-cols-[1fr_auto] gap-x-3 gap-y-1 px-4 py-3 sm:table-row sm:p-0"
              >
                <td class="order-3 text-[12px] text-secundario sm:px-4 sm:py-3 sm:text-[13px]">
                  <span class="sm:hidden">Vence el </span>{{ formatearFecha(c.vence_el) }}
                </td>
                <td class="order-1 min-w-0 sm:px-4 sm:py-3">
                  <strong class="block truncate font-bold">{{ c.concepto }}</strong>
                  <small class="text-[11px] text-secundario">
                    {{ c.categoria ?? 'Otros' }}
                    <template v-if="c.cuotas > 1">
                      · cuota {{ c.cuota }} de {{ c.cuotas }}</template
                    >
                  </small>
                </td>
                <td class="order-2 text-right font-extrabold tabular-nums sm:px-4 sm:py-3">
                  {{ formatearSoles(c.importe) }}
                </td>
                <td class="order-4 justify-self-end sm:px-4 sm:py-3">
                  <span
                    class="rounded-full px-2.5 py-1 text-[11px] font-bold whitespace-nowrap"
                    :class="ESTADOS_CUOTA[c.estado].clase"
                  >
                    {{ ESTADOS_CUOTA[c.estado].texto }}
                  </span>
                </td>
                <td
                  class="order-5 col-span-2 text-[12px] text-secundario sm:px-4 sm:py-3"
                  :class="c.pagado_el ? '' : 'hidden sm:table-cell'"
                >
                  <template v-if="c.pagado_el">
                    Pagó {{ c.pagado_por ?? 'una cuenta eliminada' }} el
                    {{ formatearFecha(c.pagado_el) }}
                  </template>
                  <template v-else>—</template>
                </td>
              </tr>
            </tbody>
            <tfoot class="border-t border-acento/40 bg-rosa-suave">
              <tr class="flex justify-between px-4 py-3 sm:table-row sm:p-0">
                <th scope="row" class="text-[13px] font-extrabold sm:px-4 sm:py-3" colspan="2">
                  Total del mes
                </th>
                <td class="text-right font-extrabold tabular-nums sm:px-4 sm:py-3">
                  {{ formatearSoles(resumen.total) }}
                </td>
                <td class="hidden sm:table-cell" colspan="2" />
              </tr>
            </tfoot>
          </table>
        </div>
        <p class="mt-3 text-[12px] text-secundario">
          Cada cuota cuenta en el mes en que vence. «Por verificar»: su pago espera tu verificación.
        </p>
      </section>
    </template>
  </section>
</template>
