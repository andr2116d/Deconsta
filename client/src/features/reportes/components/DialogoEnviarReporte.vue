<script setup lang="ts">
import { computed, ref, useId, watch } from 'vue'

import { hoyLocal, mesDe, nombreMes, sumarMeses } from '@/features/calendario/fechas'
import { useCuentaStore } from '@/features/cuenta/stores/cuenta'
import { ErrorApi } from '@/shared/api/http'
import BaseAviso from '@/shared/components/BaseAviso.vue'
import BaseBoton from '@/shared/components/BaseBoton.vue'
import BaseDialogo from '@/shared/components/BaseDialogo.vue'
import BaseIcono from '@/shared/components/BaseIcono.vue'

import { enviarPorCorreo } from '../api/reportes'

/**
 * Enviar el PDF del mes por correo: a la cuenta del gerente y, si quiere, a otras personas (su
 * contador, por ejemplo), con un mensaje corto. El servidor vuelve a revisar cada correo.
 */
/** `mes`: el que se propone; se puede elegir cualquiera de los últimos doce. */
const props = defineProps<{ abierto: boolean; mes: string }>()
const emit = defineEmits<{
  cerrar: []
  enviado: [para: string[], mes: string]
  'sesion-terminada': []
}>()

const MESES_ELEGIBLES = 12
const actual = mesDe(hoyLocal())
const meses = computed(() => {
  const lista = Array.from({ length: MESES_ELEGIBLES }, (_, i) => sumarMeses(actual, -i))
  return lista.includes(props.mes) ? lista : [props.mes, ...lista]
})
const elegido = ref(props.mes)
const idMes = useId()

const MAXIMO = 5
const cuenta = useCuentaStore()
const propio = computed(() => cuenta.cuenta?.correo ?? null)

const incluirme = ref(true)
const otros = ref<string[]>([])
const nuevo = ref('')
const mensaje = ref('')
const enviando = ref(false)
const errores = ref<{ para?: string; mensaje?: string; general?: string }>({})
const idNuevo = useId()
const idMensaje = useId()

const para = computed(() => [
  ...(incluirme.value && propio.value ? [propio.value] : []),
  ...otros.value,
])
const lleno = computed(() => para.value.length >= MAXIMO)

watch(
  () => props.abierto,
  (abierto) => {
    if (!abierto) return
    elegido.value = props.mes
    incluirme.value = true
    otros.value = []
    nuevo.value = ''
    mensaje.value = ''
    errores.value = {}
    if (!cuenta.cuenta) cuenta.cargar().catch(() => undefined)
  },
)

const FORMA = /^[^\s@]+@[^\s@]+\.[^\s@]+$/

function agregar() {
  const correo = nuevo.value.trim().toLowerCase()
  errores.value = {}
  if (!correo) return
  if (!FORMA.test(correo)) {
    errores.value = { para: 'Revisa ese correo: necesita un usuario, la @ y un dominio.' }
    return
  }
  if (!para.value.includes(correo)) {
    if (lleno.value) {
      errores.value = { para: `Puedes enviarlo a lo más a ${MAXIMO} correos a la vez.` }
      return
    }
    otros.value = [...otros.value, correo]
  }
  nuevo.value = ''
}

async function enviar() {
  if (nuevo.value.trim()) agregar()
  if (errores.value.para) return
  if (!para.value.length) {
    errores.value = { para: 'Elige al menos un correo.' }
    return
  }
  enviando.value = true
  errores.value = {}
  try {
    const { enviado_a } = await enviarPorCorreo(
      elegido.value,
      para.value,
      mensaje.value.trim() || null,
    )
    emit('enviado', enviado_a, elegido.value)
  } catch (error) {
    if (!(error instanceof ErrorApi)) {
      errores.value = { general: 'No pudimos enviar el correo. Revisa tu conexión.' }
    } else if (error.codigo === 'NO_AUTENTICADO') {
      emit('sesion-terminada')
    } else if (error.codigo === 'DATOS_INVALIDOS') {
      errores.value = { para: error.campos.para, mensaje: error.campos.mensaje }
    } else {
      errores.value = { general: error.message }
    }
  } finally {
    enviando.value = false
  }
}
</script>

<template>
  <BaseDialogo :abierto="abierto" titulo="Enviar el reporte por correo" @cerrar="emit('cerrar')">
    <template #icono>
      <BaseIcono nombre="correo" class="size-5" />
    </template>
    <p class="mt-3 text-[13px] text-secundario">
      Llega un correo con el resumen del mes y el PDF adjunto.
    </p>
    <form class="mt-4 flex flex-col gap-4" novalidate @submit.prevent="enviar">
      <div class="flex flex-col gap-1.5">
        <label :for="idMes" class="text-[12px] font-bold">Mes del reporte</label>
        <select
          :id="idMes"
          v-model="elegido"
          class="min-h-11 rounded-[7px] border border-control bg-white px-3 text-[14px] hover:border-tinta sm:max-w-[260px]"
        >
          <option v-for="m in meses" :key="m" :value="m">
            {{ nombreMes(m) }}{{ m === actual ? ' (este mes)' : '' }}
          </option>
        </select>
      </div>
      <fieldset>
        <legend class="text-[12px] font-bold">Para</legend>
        <ul class="mt-1.5 flex flex-wrap gap-2">
          <li v-if="propio">
            <label
              class="inline-flex min-h-9 cursor-pointer items-center gap-2 rounded-full border border-borde bg-white px-3 text-[13px]"
            >
              <input v-model="incluirme" type="checkbox" class="size-4 accent-acento" />
              {{ propio }} <span class="text-secundario">(tú)</span>
            </label>
          </li>
          <li
            v-for="correo in otros"
            :key="correo"
            class="inline-flex min-h-9 items-center gap-1 rounded-full bg-acento-suave pr-1 pl-3 text-[13px] text-acento"
          >
            {{ correo }}
            <button
              type="button"
              class="grid size-7 place-items-center rounded-full hover:bg-white"
              :aria-label="`Quitar ${correo}`"
              @click="otros = otros.filter((c) => c !== correo)"
            >
              <BaseIcono nombre="cerrar" class="size-3.5" />
            </button>
          </li>
        </ul>
        <div class="mt-2 flex gap-2">
          <label :for="idNuevo" class="sr-only">Agregar otro correo</label>
          <input
            :id="idNuevo"
            v-model="nuevo"
            type="email"
            inputmode="email"
            autocomplete="email"
            placeholder="contadora@estudio.pe"
            :disabled="lleno"
            :aria-invalid="errores.para ? 'true' : undefined"
            class="min-h-11 min-w-0 flex-1 rounded-[7px] border bg-white px-3 text-[14px] disabled:bg-fondo"
            :class="errores.para ? 'border-error' : 'border-control hover:border-tinta'"
            @keydown.enter.prevent="agregar"
          />
          <BaseBoton variante="secundario" :deshabilitado="lleno" @click="agregar">
            Agregar
          </BaseBoton>
        </div>
        <p v-if="errores.para" class="mt-1 text-[12px] text-error">{{ errores.para }}</p>
      </fieldset>

      <div>
        <label :for="idMensaje" class="text-[12px] font-bold">
          Mensaje <span class="font-normal text-secundario">(opcional)</span>
        </label>
        <textarea
          :id="idMensaje"
          v-model="mensaje"
          rows="2"
          maxlength="500"
          placeholder="Te paso el reporte del mes."
          :aria-invalid="errores.mensaje ? 'true' : undefined"
          class="mt-1.5 w-full rounded-[7px] border bg-white px-3 py-2.5 text-[14px]"
          :class="errores.mensaje ? 'border-error' : 'border-control hover:border-tinta'"
        />
        <p v-if="errores.mensaje" class="mt-1 text-[12px] text-error">{{ errores.mensaje }}</p>
      </div>

      <BaseAviso v-if="errores.general" tono="error">{{ errores.general }}</BaseAviso>

      <div class="flex flex-col-reverse gap-2 sm:flex-row sm:justify-end">
        <BaseBoton variante="discreto" @click="emit('cerrar')">Cancelar</BaseBoton>
        <BaseBoton tipo="submit" :cargando="enviando">Enviar</BaseBoton>
      </div>
    </form>
  </BaseDialogo>
</template>
