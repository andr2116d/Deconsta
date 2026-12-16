<script setup lang="ts">
import { computed, onMounted, ref } from 'vue'
import { RouterLink } from 'vue-router'

import { useSesionStore } from '@/features/acceso/stores/sesion'
import type { Categoria } from '@/features/categorias/types'
import { useOpcionesRegistroStore } from '@/features/deudas/stores/opcionesRegistro'
import { formatearSoles } from '@/features/reglas/importes'
import PagarConYape from '@/features/yape/components/PagarConYape.vue'
import BaseAviso from '@/shared/components/BaseAviso.vue'
import BaseIcono from '@/shared/components/BaseIcono.vue'

import { paraHoy } from '../cuotas'
import type { CuotaPanel, Jornada } from '../types'
import ListaDeudas from './ListaDeudas.vue'
import MorasPendientes from './MorasPendientes.vue'

/**
 * La jornada de la asistente: la lista de lo que falta pagar, primero lo que toca hoy (lo que el
 * gerente devolvió o le pidió, lo vencido y lo que vence hoy) y luego el resto del mes. Lo que
 * cobra un proveedor se paga aquí mismo con «Pagar ahora», con su mora del día; lo demás, subiendo
 * el voucher. Arriba, la mora que quedó pendiente.
 */
const props = defineProps<{
  jornada: Jornada
  hoy: string
  categoriaDe: (id: string | null) => Categoria | undefined
}>()

const emit = defineEmits<{ actualizar: []; 'sesion-terminada': [] }>()

const sesion = useSesionStore()
const opciones = useOpcionesRegistroStore()
onMounted(() => void opciones.cargar().catch(() => undefined))
const pagaAhora = (c: CuotaPanel) => Boolean(c.de_proveedor && opciones.opciones?.pago_celular)
const pagando = ref<CuotaPanel | null>(null)
const aviso = ref<{ tono: 'exito' | 'aviso'; texto: string } | null>(null)

function alPagar(c: CuotaPanel) {
  aviso.value = { tono: 'exito', texto: `Pagaste «${c.concepto}». Ya quedó registrado.` }
  emit('actualizar')
}

function noDisponible(motivo: string) {
  aviso.value = { tono: 'aviso', texto: motivo }
  pagando.value = null
}
const gerente = computed(() => props.jornada.gerente.split(' ')[0] ?? props.jornada.gerente)
const cuotas = computed(() => {
  const { hoy, despues } = paraHoy(props.jornada.cuotas, props.hoy, sesion.usuario?.id)
  return [...hoy, ...despues]
})

function nota(c: CuotaPanel) {
  if (c.devuelta)
    return { texto: `${gerente.value} devolvió tu pago: «${c.devuelta}»`, clase: 'text-aviso' }
  if (c.pedido && c.pedido.asistente_id === sesion.usuario?.id)
    return {
      texto: c.pedido.nota
        ? `${gerente.value} te pidió pagarla: «${c.pedido.nota}»`
        : `${gerente.value} te pidió pagarla`,
      clase: 'text-acento',
    }
  return null
}
</script>

<template>
  <div class="flex flex-col gap-6">
    <BaseAviso v-if="aviso" :tono="aviso.tono" role="status">{{ aviso.texto }}</BaseAviso>

    <MorasPendientes
      :moras="jornada.moras_pendientes ?? []"
      @completada="emit('actualizar')"
      @sesion-terminada="emit('sesion-terminada')"
    />

    <ListaDeudas
      titulo="Lo que falta pagar"
      :cuotas="cuotas"
      :hoy="hoy"
      :categoria-de="categoriaDe"
      :nota="nota"
      :paga-ahora="pagaAhora"
      vacio="Nada que pagar este mes. Si llega un recibo, regístralo."
      @pagar-ahora="(c) => ((aviso = null), (pagando = c))"
    />

    <PagarConYape
      v-if="pagando"
      :key="`${pagando.deuda_id}-${pagando.cuota}`"
      :deuda-id="pagando.deuda_id"
      :cuota="pagando.cuota"
      inmediato
      solo-dialogo
      @pagado="alPagar(pagando!)"
      @cerrado="pagando = null"
      @no-disponible="noDisponible"
    />

    <section
      v-if="!opciones.simple"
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
