<script setup lang="ts">
import { computed } from 'vue'
import { RouterLink } from 'vue-router'

import { useSesionStore } from '@/features/acceso/stores/sesion'
import InsigniaCategoria from '@/features/categorias/components/InsigniaCategoria.vue'
import type { Categoria } from '@/features/categorias/types'
import { nombresLugares } from '@/features/deudas/catalogo'
import { formatearSoles } from '@/features/reglas/importes'
import BaseIcono from '@/shared/components/BaseIcono.vue'

import { cuandoCorto, fechaCorta, paraHoy, sumar, urgencia } from '../cuotas'
import type { CuotaPanel, Jornada } from '../types'
import ReglaDelMes from './ReglaDelMes.vue'

/**
 * La jornada de la asistente: lo que toca pagar hoy, en el orden en que conviene hacerlo, cada uno
 * con su razón y su botón para dejar el comprobante; lo del resto del mes, en una lista corta.
 */
const props = defineProps<{
  jornada: Jornada
  hoy: string
  categoriaDe: (id: string | null) => Categoria | undefined
}>()

const sesion = useSesionStore()
const gerente = computed(() => props.jornada.gerente.split(' ')[0] ?? props.jornada.gerente)
const listas = computed(() => paraHoy(props.jornada.cuotas, props.hoy, sesion.usuario?.id))

type Motivo = { texto: string; clase: string; borde: string }

function motivo(c: CuotaPanel): Motivo {
  if (c.devuelta)
    return {
      texto: `${gerente.value} devolvió tu pago: «${c.devuelta}»`,
      clase: 'text-aviso',
      borde: 'border-aviso/70',
    }
  if (c.pedido && c.pedido.asistente_id === sesion.usuario?.id)
    return {
      texto: c.pedido.nota
        ? `${gerente.value} te pidió pagarla: «${c.pedido.nota}»`
        : `${gerente.value} te pidió pagarla`,
      clase: 'text-acento',
      borde: 'border-acento/60',
    }
  if (urgencia(c, props.hoy) === 'vencido')
    return {
      texto: cuandoCorto(c.vence_el, props.hoy).replace(/^v/, 'V'),
      clase: 'text-error',
      borde: 'border-error/50',
    }
  return { texto: 'Vence hoy', clase: 'text-acento', borde: 'border-borde' }
}

const destino = (c: CuotaPanel) => ({
  name: 'registrar-pago',
  query: { deuda: c.deuda_id, cuota: c.cuota },
})
</script>

<template>
  <div class="flex flex-col gap-8">
    <section aria-labelledby="titulo-hoy">
      <div class="mb-3 flex flex-wrap items-baseline justify-between gap-2">
        <h2 id="titulo-hoy" class="text-[17px] font-extrabold">Para hoy, en este orden</h2>
        <span v-if="listas.hoy.length" class="text-[13px] font-extrabold text-secundario">
          {{ formatearSoles(sumar(listas.hoy)) }}
        </span>
      </div>

      <ol v-if="listas.hoy.length" class="flex flex-col gap-3">
        <li
          v-for="c in listas.hoy"
          :key="`${c.deuda_id}-${c.cuota}`"
          class="rounded-[16px] border-2 bg-white p-4 sm:p-5"
          :class="motivo(c).borde"
        >
          <p class="text-[12px] font-bold" :class="motivo(c).clase">{{ motivo(c).texto }}</p>
          <div class="mt-2 flex items-start gap-3">
            <InsigniaCategoria
              :icono="categoriaDe(c.categoria_id)?.icono ?? 'etiqueta'"
              :color="categoriaDe(c.categoria_id)?.color ?? 'ciruela'"
            />
            <div class="min-w-0 flex-1">
              <h3 class="text-[17px] leading-tight font-extrabold">{{ c.concepto }}</h3>
              <p class="mt-0.5 text-[12px] text-secundario">
                Se paga en {{ nombresLugares(c.lugares_pago).toLowerCase() }}
                <template v-if="c.cuotas > 1">, cuota {{ c.cuota }} de {{ c.cuotas }}</template>
              </p>
            </div>
            <strong class="shrink-0 text-[22px] leading-none font-extrabold tracking-[-0.02em]">
              {{ formatearSoles(c.importe) }}
            </strong>
          </div>
          <RouterLink
            :to="destino(c)"
            class="mt-4 inline-flex min-h-11 w-full items-center justify-center gap-2 rounded-[9px] bg-acento px-4 text-[13px] font-bold text-white transition-colors duration-200 hover:bg-acento-hover sm:w-auto"
          >
            <BaseIcono nombre="check" class="size-4" />
            {{ c.devuelta ? 'Volver a subir el comprobante' : 'Ya pagué, subir comprobante' }}
          </RouterLink>
        </li>
      </ol>

      <div
        v-else
        class="flex flex-col items-center rounded-[16px] border border-dashed border-borde bg-white px-6 py-10 text-center"
      >
        <span
          aria-hidden="true"
          class="grid size-14 place-items-center rounded-[16px] bg-exito-fondo text-exito"
        >
          <BaseIcono nombre="check" class="size-6" />
        </span>
        <p class="mt-4 text-[17px] font-extrabold">Nada que pagar hoy.</p>
        <p class="mt-1 max-w-[44ch] text-[13px] text-secundario">
          Si llega un recibo, regístralo. Lo del resto del mes está abajo.
        </p>
      </div>
    </section>

    <section v-if="listas.despues.length" aria-labelledby="titulo-despues">
      <div class="mb-3 flex flex-wrap items-baseline justify-between gap-2">
        <h2 id="titulo-despues" class="text-[15px] font-extrabold">Más adelante este mes</h2>
        <span class="text-[13px] font-extrabold text-secundario">
          {{ formatearSoles(sumar(listas.despues)) }}
        </span>
      </div>
      <ul class="flex flex-col divide-y divide-borde rounded-[14px] border border-borde bg-white">
        <li
          v-for="c in listas.despues"
          :key="`${c.deuda_id}-${c.cuota}`"
          class="flex items-center gap-3 px-4 py-3"
        >
          <span class="w-14 shrink-0 text-[12px] font-bold text-secundario">
            {{ fechaCorta(c.vence_el) }}
          </span>
          <span class="min-w-0 flex-1 truncate text-[13px] font-bold">{{ c.concepto }}</span>
          <strong class="text-[13px]">{{ formatearSoles(c.importe) }}</strong>
          <RouterLink
            :to="destino(c)"
            class="shrink-0 text-[12px] font-bold text-acento hover:underline"
          >
            Ya pagué
          </RouterLink>
        </li>
      </ul>
    </section>

    <section
      v-if="jornada.cuotas.length"
      aria-label="El mes día por día"
      class="rounded-[16px] border border-borde bg-white p-5"
    >
      <ReglaDelMes :cuotas="jornada.cuotas" :hoy="hoy" />
    </section>

    <section
      class="flex flex-col gap-2 rounded-[14px] bg-white p-4 text-[13px] sm:flex-row sm:items-center sm:justify-between"
    >
      <p class="flex items-start gap-2">
        <BaseIcono nombre="escudo" class="mt-0.5 size-4 shrink-0 text-acento" />
        <span>
          <template v-if="jornada.en_manos_del_gerente">
            {{ jornada.en_manos_del_gerente }}
            {{
              jornada.en_manos_del_gerente === 1
                ? 'registro tuyo espera'
                : 'registros tuyos esperan'
            }}
            a {{ gerente }}.
          </template>
          <template v-else>Nada tuyo espera a {{ gerente }}.</template>
          <template v-if="jornada.limite">
            Lo que pase de {{ formatearSoles(jornada.limite) }} o sea de otro titular se paga cuando
            lo autorice.
          </template>
        </span>
      </p>
      <RouterLink
        :to="{ name: 'mis-registros' }"
        class="inline-flex shrink-0 items-center gap-1 font-bold text-acento hover:underline"
      >
        Ver mis registros
        <BaseIcono nombre="derecha" class="size-4" />
      </RouterLink>
    </section>
  </div>
</template>
