<script setup lang="ts">
import { computed, ref } from 'vue'

import { nombreMes } from '@/features/calendario/fechas'
import { ErrorApi } from '@/shared/api/http'
import BaseBoton from '@/shared/components/BaseBoton.vue'
import BaseIcono from '@/shared/components/BaseIcono.vue'

import { guardarPdf } from '../descarga'
import DialogoEnviarReporte from './DialogoEnviarReporte.vue'

/** Las acciones sobre el reporte de un mes: descargarlo en PDF o enviarlo por correo. */
const props = defineProps<{ mes: string }>()
const emit = defineEmits<{ 'sesion-terminada': [] }>()

const descargando = ref(false)
const fallo = ref(false)
const enviar = ref(false)
const enviadoA = ref<string[]>([])
const nombre = computed(() => nombreMes(props.mes).split(' ')[0] ?? props.mes)

async function descargar() {
  descargando.value = true
  fallo.value = false
  try {
    await guardarPdf(props.mes)
  } catch (error) {
    if (error instanceof ErrorApi && error.codigo === 'NO_AUTENTICADO') emit('sesion-terminada')
    else fallo.value = true
  } finally {
    descargando.value = false
  }
}

function enviado(para: string[]) {
  enviar.value = false
  enviadoA.value = para
}
</script>

<template>
  <div class="flex flex-col items-start gap-2 sm:items-end">
    <div class="flex flex-wrap gap-2">
      <BaseBoton variante="secundario" :cargando="descargando" @click="descargar">
        <BaseIcono v-if="!descargando" nombre="descarga" class="size-4" />
        Descargar PDF
      </BaseBoton>
      <BaseBoton variante="secundario" @click="((enviadoA = []), (enviar = true))">
        <BaseIcono nombre="correo" class="size-4" />
        Enviar por correo
      </BaseBoton>
    </div>
    <p v-if="fallo" role="alert" class="text-[12px] font-bold text-error">
      No pudimos preparar el PDF. Inténtalo de nuevo.
    </p>
    <p v-if="enviadoA.length" role="status" class="text-[12px] font-bold text-exito">
      Reporte enviado a {{ enviadoA.join(', ') }}.
    </p>
    <DialogoEnviarReporte
      :abierto="enviar"
      :mes="mes"
      :nombre-mes="nombre"
      @cerrar="enviar = false"
      @enviado="enviado"
      @sesion-terminada="emit('sesion-terminada')"
    />
  </div>
</template>
