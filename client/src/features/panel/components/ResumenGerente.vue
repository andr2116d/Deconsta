<script setup lang="ts">
import { computed } from 'vue'
import type { RouteLocationRaw } from 'vue-router'
import { RouterLink } from 'vue-router'

import { cuandoVence, mesDe, nombreMes } from '@/features/calendario/fechas'
import InsigniaCategoria from '@/features/categorias/components/InsigniaCategoria.vue'
import type { Categoria } from '@/features/categorias/types'
import AccionPedido from '@/features/pagos/components/AccionPedido.vue'
import { formatearSoles } from '@/features/reglas/importes'
import BaseIcono from '@/shared/components/BaseIcono.vue'
import type { NombreIcono } from '@/shared/components/iconos'

import { agrupar, cuandoCorto } from '../cuotas'
import type { Pendiente, Resumen, TipoPendiente } from '../types'
import ReglaDelMes from './ReglaDelMes.vue'

/**
 * El resumen del gerente: cómo va el mes (la barra del dinero y la regla de los días), lo que falta
 * pagar ordenado por lo que apura y lo que espera su decisión.
 */
const props = defineProps<{
  resumen: Resumen
  hoy: string
  categoriaDe: (id: string | null) => Categoria | undefined
}>()
const emit = defineEmits<{ cambio: [] }>()

const TIPOS: Record<TipoPendiente, { texto: string; icono: NombreIcono }> = {
  autorizar_deuda: { texto: 'Autorizar la deuda', icono: 'escudo' },
  revisar_deuda: { texto: 'Dar visto bueno', icono: 'documento' },
  verificar_pago: { texto: 'Verificar el pago', icono: 'check' },
  aprobar_mora: { texto: 'Aprobar la mora', icono: 'alerta' },
}

function destino(p: Pendiente): RouteLocationRaw {
  if (p.tipo === 'verificar_pago') return { name: 'por-verificar', query: { pago: p.id } }
  if (p.tipo === 'aprobar_mora') return { name: 'por-verificar' }
  return { name: 'por-autorizar', query: { deuda: p.deuda_id } }
}

const nombre = computed(() => nombreMes(mesDe(props.hoy)).split(' ')[0] ?? '')
const grupos = computed(() => agrupar(props.resumen.cuotas, props.hoy))

/** La barra del dinero del mes: qué parte está pagada, cuál espera verificación y cuál falta. */
const barra = computed(() => {
  const m = props.resumen.mes
  const total = Number(m.total)
  const parte = (valor: string) => (total > 0 ? (Number(valor) / total) * 100 : 0)
  const vencido = Number(m.vencido)
  return [
    { clave: 'pagado', ancho: parte(m.pagado), clase: 'bg-exito' },
    { clave: 'verificar', ancho: parte(m.por_verificar), clase: 'bg-aviso' },
    { clave: 'vencido', ancho: parte(String(vencido)), clase: 'bg-error' },
    {
      clave: 'falta',
      ancho: parte(String(Number(m.por_pagar) - vencido)),
      clase: 'bg-acento-suave',
    },
  ].filter((s) => s.ancho > 0)
})
const avance = computed(() => {
  const m = props.resumen.mes
  const total = Number(m.total)
  return total > 0 ? Math.round(((Number(m.pagado) + Number(m.por_verificar)) / total) * 100) : 0
})
</script>

<template>
  <div class="flex flex-col gap-6">
    <section
      aria-labelledby="titulo-mes"
      class="rounded-[18px] border border-borde bg-white p-5 sm:p-6"
    >
      <div class="flex flex-wrap items-baseline justify-between gap-x-4 gap-y-1">
        <h2 id="titulo-mes" class="text-[15px] font-extrabold">
          {{ nombre }}: {{ avance }}% pagado
        </h2>
        <p class="text-[12px] text-secundario">
          {{ formatearSoles(resumen.mes.total) }} vencen este mes
        </p>
      </div>

      <div
        class="mt-3 flex h-3 overflow-hidden rounded-full bg-fondo"
        role="img"
        :aria-label="`${avance}% de lo de ${nombre} ya está pagado o esperando verificación`"
      >
        <span
          v-for="s in barra"
          :key="s.clave"
          class="h-full first:rounded-l-full last:rounded-r-full"
          :class="s.clase"
          :style="{ width: `${s.ancho}%` }"
        />
      </div>

      <dl class="mt-3 grid grid-cols-2 gap-x-4 gap-y-2 text-[12px] sm:grid-cols-4">
        <div>
          <dt class="flex items-center gap-1.5 text-secundario">
            <span class="size-2 rounded-full bg-exito" />Pagado
          </dt>
          <dd class="text-[15px] font-extrabold">{{ formatearSoles(resumen.mes.pagado) }}</dd>
        </div>
        <div>
          <dt class="flex items-center gap-1.5 text-secundario">
            <span class="size-2 rounded-full bg-aviso" />Por verificar
          </dt>
          <dd class="text-[15px] font-extrabold">
            {{ formatearSoles(resumen.mes.por_verificar) }}
          </dd>
        </div>
        <div>
          <dt class="flex items-center gap-1.5 text-secundario">
            <span class="size-2 rounded-full bg-error" />Vencido
          </dt>
          <dd
            class="text-[15px] font-extrabold"
            :class="Number(resumen.mes.vencido) ? 'text-error' : ''"
          >
            {{ formatearSoles(resumen.mes.vencido) }}
          </dd>
        </div>
        <div>
          <dt class="flex items-center gap-1.5 text-secundario">
            <span class="size-2 rounded-full bg-acento-suave ring-1 ring-acento/30" />Falta pagar
          </dt>
          <dd class="text-[15px] font-extrabold">
            {{ formatearSoles(Number(resumen.mes.por_pagar) - Number(resumen.mes.vencido)) }}
          </dd>
        </div>
      </dl>

      <p
        v-if="resumen.mes.cuotas_atrasadas"
        class="mt-3 rounded-[10px] bg-error-fondo px-3 py-2 text-[12px] text-error"
      >
        Además siguen sin pagarse {{ resumen.mes.cuotas_atrasadas }}
        {{ resumen.mes.cuotas_atrasadas === 1 ? 'cuota' : 'cuotas' }} de meses anteriores por
        {{ formatearSoles(resumen.mes.atrasado) }}.
      </p>

      <ReglaDelMes v-if="resumen.cuotas.length" :cuotas="resumen.cuotas" :hoy="hoy" class="mt-6" />
    </section>

    <div class="grid items-start gap-6 lg:grid-cols-[minmax(0,1fr)_320px]">
      <section aria-labelledby="titulo-falta">
        <h2 id="titulo-falta" class="mb-3 text-[17px] font-extrabold">Lo que falta pagar</h2>
        <div v-if="grupos.length" class="flex flex-col gap-5">
          <section v-for="g in grupos" :key="g.urgencia" :aria-label="g.titulo">
            <div
              class="mb-2 flex items-baseline justify-between gap-2 border-b pb-1.5"
              :class="g.urgencia === 'vencido' ? 'border-error/40' : 'border-borde'"
            >
              <h3
                class="text-[13px] font-extrabold"
                :class="g.urgencia === 'vencido' ? 'text-error' : ''"
              >
                {{ g.titulo }}
              </h3>
              <span
                class="text-[13px] font-extrabold"
                :class="g.urgencia === 'vencido' ? 'text-error' : 'text-secundario'"
              >
                {{ formatearSoles(g.total) }}
              </span>
            </div>
            <ul class="flex flex-col">
              <li
                v-for="c in g.cuotas"
                :key="`${c.deuda_id}-${c.cuota}`"
                class="flex flex-wrap items-center gap-x-3 gap-y-2 py-2.5"
              >
                <InsigniaCategoria
                  :icono="categoriaDe(c.categoria_id)?.icono ?? 'etiqueta'"
                  :color="categoriaDe(c.categoria_id)?.color ?? 'ciruela'"
                  tamano="pequeno"
                />
                <div class="min-w-0 flex-1">
                  <p class="truncate text-[14px] font-bold">{{ c.concepto }}</p>
                  <p
                    class="text-[12px]"
                    :class="g.urgencia === 'vencido' ? 'text-error' : 'text-secundario'"
                  >
                    {{ cuandoCorto(c.vence_el, hoy) }}
                    <template v-if="c.cuotas > 1">, cuota {{ c.cuota }} de {{ c.cuotas }}</template>
                  </p>
                </div>
                <strong class="text-[15px] font-extrabold">{{ formatearSoles(c.importe) }}</strong>
                <div class="w-full sm:w-auto">
                  <AccionPedido
                    :deuda-id="c.deuda_id"
                    :cuota="c.cuota"
                    :concepto="c.concepto"
                    :importe="c.importe"
                    :vence-el="c.vence_el"
                    :pedido="c.pedido"
                    @cambio="emit('cambio')"
                  />
                </div>
              </li>
            </ul>
          </section>
          <RouterLink
            :to="{ name: 'pagos-por-completar' }"
            class="inline-flex items-center gap-1 self-start text-[13px] font-bold text-acento hover:underline"
          >
            Abrir Por pagar
            <BaseIcono nombre="derecha" class="size-4" />
          </RouterLink>
        </div>
        <p
          v-else
          class="rounded-[14px] border border-dashed border-borde bg-white px-4 py-8 text-center text-[13px] text-secundario"
        >
          Todo lo de {{ nombre.toLowerCase() }} está pagado y no queda nada atrasado.
        </p>
      </section>

      <aside aria-labelledby="titulo-decision" class="flex flex-col gap-3">
        <h2 id="titulo-decision" class="text-[17px] font-extrabold">Espera tu decisión</h2>
        <ul v-if="resumen.pendientes.length" class="flex flex-col gap-2">
          <li v-for="p in resumen.pendientes" :key="`${p.tipo}-${p.id}`">
            <RouterLink
              :to="destino(p)"
              class="flex items-center gap-3 rounded-[12px] border border-borde bg-white px-3.5 py-3 transition-colors duration-200 hover:border-acento"
            >
              <span
                aria-hidden="true"
                class="grid size-8 shrink-0 place-items-center rounded-[9px] bg-acento-suave text-acento"
              >
                <BaseIcono :nombre="TIPOS[p.tipo].icono" class="size-4" />
              </span>
              <span class="min-w-0 flex-1">
                <strong class="block truncate text-[13px]">{{ p.concepto }}</strong>
                <small class="block text-[11px] text-secundario">
                  {{ TIPOS[p.tipo].texto }}, de {{ p.por.split(' ')[0] }}
                </small>
                <small class="block text-[11px] text-secundario">
                  {{ cuandoVence(p.vence_el, hoy) }}
                </small>
              </span>
              <strong class="shrink-0 text-[13px]">{{ formatearSoles(p.importe) }}</strong>
            </RouterLink>
          </li>
        </ul>
        <p v-else class="rounded-[12px] bg-white px-4 py-4 text-[13px] text-secundario">
          Nada espera tu decisión. Lo que registren o paguen tus asistentes llegará aquí.
        </p>
        <RouterLink
          :to="{ name: 'historial' }"
          class="inline-flex items-center gap-1 self-start text-[13px] font-bold text-acento hover:underline"
        >
          Ver todos los movimientos
          <BaseIcono nombre="derecha" class="size-4" />
        </RouterLink>
      </aside>
    </div>
  </div>
</template>
