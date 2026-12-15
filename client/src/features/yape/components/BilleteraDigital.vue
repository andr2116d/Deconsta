<script setup lang="ts">
import { computed, onMounted, reactive, ref, watch } from 'vue'

import TarjetaCuenta from '@/features/cuenta/components/TarjetaCuenta.vue'
import { useCuentaStore } from '@/features/cuenta/stores/cuenta'
import { BILLETERAS, celular } from '@/features/proveedores/formato'
import type { TipoBilletera } from '@/features/proveedores/types'
import { ErrorApi } from '@/shared/api/http'
import BaseAviso from '@/shared/components/BaseAviso.vue'
import BaseBoton from '@/shared/components/BaseBoton.vue'
import BaseCampo from '@/shared/components/BaseCampo.vue'
import BaseIcono from '@/shared/components/BaseIcono.vue'

import { guardarBilletera, listarBilleteras, quitarBilletera } from '../api/yape'
import type { BilleteraGerente } from '../types'

/**
 * Las billeteras digitales del gerente: su Yape y su Plin, cada uno con el celular que usa y su
 * clave. Con la de Yape sus asistentes pagan desde Deconsta, en la PC donde está conectado su
 * celular. Las claves nunca se muestran.
 */
const cuenta = useCuentaStore()

const billeteras = ref<BilleteraGerente[]>([])
const habilitado = ref(true)
/** Una billetera nueva, o con otro número, se verifica con el servicio antes de guardarse. */
const verifica = computed(
  () => habilitado.value && guardada(datos.tipo)?.numero !== datos.numero.replace(/\D/g, ''),
)
const cargada = ref(false)
const fallo = ref<string | null>(null)
const exito = ref<string | null>(null)

/** La billetera que se edita, o 'nueva' para agregar una. */
const editando = ref<TipoBilletera | 'nueva' | null>(null)
const datos = reactive({ tipo: 'yape' as TipoBilletera, numero: '', clave: '' })
const errores = ref<Record<string, string>>({})
const enviando = ref(false)
const quitando = ref<TipoBilletera | null>(null)

const TIPOS = Object.keys(BILLETERAS) as TipoBilletera[]
const libres = computed(() => TIPOS.filter((t) => !billeteras.value.some((b) => b.tipo === t)))
const guardada = (tipo: TipoBilletera) => billeteras.value.find((b) => b.tipo === tipo)
/** El celular de Mis datos, si es uno peruano de 9 dígitos. */
const celularPropio = computed(() => {
  const digitos = (cuenta.cuenta?.telefono ?? '').replace(/\D/g, '').replace(/^51(?=9\d{8}$)/, '')
  return /^9\d{8}$/.test(digitos) ? digitos : ''
})
const formulario = computed(() => cargada.value && editando.value !== null)

function mensaje(causa: unknown, otro: string) {
  return causa instanceof ErrorApi ? causa.message : otro
}

async function cargar() {
  try {
    const respuesta = await listarBilleteras()
    billeteras.value = respuesta.billeteras
    habilitado.value = respuesta.habilitado
    cargada.value = true
    if (!billeteras.value.length) abrir('nueva')
  } catch (causa) {
    fallo.value = mensaje(causa, 'No pudimos cargar tus billeteras.')
  }
}

function abrir(cual: TipoBilletera | 'nueva') {
  exito.value = null
  errores.value = {}
  const tipo = cual === 'nueva' ? (libres.value[0] ?? 'yape') : cual
  datos.tipo = tipo
  datos.numero = guardada(tipo)?.numero ?? celularPropio.value
  datos.clave = ''
  editando.value = cual
}

function cancelar() {
  editando.value = null
  datos.clave = ''
}

/** Yape: 6 dígitos. Plin vive en la app de cada banco: hasta 20 caracteres, sin espacios. */
function escribirClave(valor: string) {
  datos.clave =
    datos.tipo === 'yape'
      ? valor.replace(/\D/g, '').slice(0, 6)
      : valor.replace(/\s/g, '').slice(0, 20)
}

async function guardar() {
  if (enviando.value) return
  enviando.value = true
  errores.value = {}
  fallo.value = null
  try {
    const respuesta = await guardarBilletera({
      tipo: datos.tipo,
      numero: datos.numero,
      ...(datos.clave ? { clave: datos.clave } : {}),
    })
    billeteras.value = respuesta.billeteras
    exito.value = `${BILLETERAS[datos.tipo]} guardado.`
    editando.value = null
  } catch (causa) {
    if (causa instanceof ErrorApi && Object.keys(causa.campos).length) errores.value = causa.campos
    else fallo.value = mensaje(causa, 'No pudimos guardar la billetera.')
  } finally {
    // La clave no se queda en la memoria del formulario.
    datos.clave = ''
    enviando.value = false
  }
}

async function quitar(tipo: TipoBilletera) {
  quitando.value = tipo
  fallo.value = null
  try {
    await quitarBilletera(tipo)
    billeteras.value = billeteras.value.filter((b) => b.tipo !== tipo)
    exito.value = `Quitaste tu ${BILLETERAS[tipo]}.`
    if (editando.value === tipo) editando.value = null
  } catch (causa) {
    fallo.value = mensaje(causa, 'No pudimos quitar la billetera.')
  } finally {
    quitando.value = null
  }
}

// La clave escrita para una billetera no pasa a la otra.
watch(
  () => datos.tipo,
  () => {
    datos.clave = ''
  },
)

// Mis datos puede llegar después de abrir el formulario: el celular se completa igual.
watch(celularPropio, (propio) => {
  if (editando.value === 'nueva' && !datos.numero) datos.numero = propio
})

onMounted(cargar)
</script>

<template>
  <TarjetaCuenta
    titulo="Billetera digital"
    descripcion="Tu Yape y tu Plin. Con tu Yape, tus asistentes pagan a los proveedores que lo tienen."
    :cargando="!cargada && !fallo"
    compacta
  >
    <template #acciones>
      <BaseBoton
        v-if="cargada && libres.length && editando === null"
        variante="discreto"
        @click="abrir('nueva')"
      >
        <BaseIcono nombre="mas" class="size-4" />
        Agregar
      </BaseBoton>
    </template>

    <div class="flex flex-col gap-3">
      <BaseAviso v-if="fallo" tono="error">{{ fallo }}</BaseAviso>
      <BaseAviso v-if="exito" tono="exito">{{ exito }}</BaseAviso>

      <ul v-if="billeteras.length" class="flex flex-col divide-y divide-borde">
        <li
          v-for="billetera in billeteras"
          :key="billetera.tipo"
          class="flex flex-wrap items-center gap-3 py-2.5 first:pt-0 last:pb-0"
        >
          <span
            aria-hidden="true"
            class="grid size-9 shrink-0 place-items-center rounded-[10px] text-[12px] font-extrabold text-white"
            :class="billetera.tipo === 'yape' ? 'bg-[#742384]' : 'bg-[#00a5b5]'"
          >
            {{ BILLETERAS[billetera.tipo].slice(0, 1) }}
          </span>
          <div class="min-w-0 flex-1">
            <p class="text-[13px] font-bold">
              {{ BILLETERAS[billetera.tipo] }}
              <span class="ml-1 font-normal text-secundario tabular-nums">
                {{ celular(billetera.numero) }}
              </span>
            </p>
            <p class="text-[11px]">
              <span v-if="!billetera.con_clave" class="font-bold text-aviso">Sin clave</span>
              <span v-else-if="billetera.tipo === 'yape'" class="font-bold text-exito">
                Clave guardada · listo para pagar
              </span>
              <span v-else class="font-bold text-exito">Clave guardada</span>
              <span
                v-if="billetera.tipo === 'yape' && billetera.con_clave && !habilitado"
                class="text-secundario"
              >
                · apagado en esta PC
              </span>
            </p>
          </div>
          <div class="flex gap-1">
            <BaseBoton variante="discreto" @click="abrir(billetera.tipo)">
              <BaseIcono nombre="lapiz" class="size-4" />
              <span class="sr-only sm:not-sr-only">Editar</span>
            </BaseBoton>
            <BaseBoton
              variante="discreto"
              :cargando="quitando === billetera.tipo"
              @click="quitar(billetera.tipo)"
            >
              <BaseIcono nombre="cerrar" class="size-4" />
              <span class="sr-only sm:not-sr-only">Quitar</span>
            </BaseBoton>
          </div>
        </li>
      </ul>

      <form
        v-if="formulario"
        novalidate
        autocomplete="off"
        class="rounded-[12px] border border-borde bg-fondo/60 p-4"
        @submit.prevent="guardar"
      >
        <div
          v-if="editando === 'nueva'"
          class="mb-3 flex gap-2"
          role="radiogroup"
          aria-label="Billetera"
        >
          <label
            v-for="tipo in libres"
            :key="tipo"
            class="inline-flex min-h-10 cursor-pointer items-center rounded-[9px] border px-4 text-[13px] font-bold transition-colors"
            :class="
              datos.tipo === tipo
                ? 'border-acento bg-acento-suave text-acento'
                : 'border-borde bg-white text-secundario hover:border-acento'
            "
          >
            <input v-model="datos.tipo" type="radio" :value="tipo" class="sr-only" />
            {{ BILLETERAS[tipo] }}
          </label>
        </div>
        <p v-else class="mb-3 text-[13px] font-bold">{{ BILLETERAS[datos.tipo] }}</p>

        <div class="grid gap-x-3 sm:grid-cols-2">
          <BaseCampo
            v-model="datos.numero"
            etiqueta="Celular afiliado"
            tipo="tel"
            modo-entrada="numeric"
            prefijo="+51"
            :maximo="11"
            :error="errores.numero"
            :ayuda="
              celularPropio && datos.numero.replace(/\D/g, '') === celularPropio
                ? 'El de Mis datos.'
                : undefined
            "
          />
          <BaseCampo
            :key="datos.tipo"
            :model-value="datos.clave"
            :etiqueta="`Clave de ${BILLETERAS[datos.tipo]}`"
            tipo="password"
            :modo-entrada="datos.tipo === 'yape' ? 'numeric' : 'text'"
            autocompletar="off"
            :maximo="datos.tipo === 'yape' ? 6 : 20"
            :error="errores.clave"
            :ayuda="
              guardada(datos.tipo)?.con_clave
                ? 'Déjala vacía para conservar la guardada.'
                : datos.tipo === 'yape'
                  ? 'Los 6 dígitos con los que entras a Yape.'
                  : 'La clave con la que entras a Plin en la app de tu banco.'
            "
            @update:model-value="escribirClave"
          />
        </div>
        <p
          v-if="enviando && verifica"
          role="status"
          class="flex items-center gap-2 rounded-[7px] bg-acento-suave px-3 py-2 text-[12px] font-bold text-acento"
        >
          <span
            aria-hidden="true"
            class="size-3.5 shrink-0 animate-girar rounded-full border-2 border-current border-t-transparent"
          />
          Estamos verificando que el {{ BILLETERAS[datos.tipo] }} esté a tu nombre.
        </p>
        <p v-else-if="habilitado && verifica" class="text-[11px] text-secundario">
          Al guardar, verificamos que el número esté a tu nombre.
        </p>
        <div class="flex flex-col-reverse gap-2 sm:flex-row sm:justify-end">
          <BaseBoton
            v-if="billeteras.length"
            variante="discreto"
            :deshabilitado="enviando"
            @click="cancelar"
          >
            Cancelar
          </BaseBoton>
          <BaseBoton tipo="submit" :cargando="enviando">
            <BaseIcono nombre="candado" class="size-4" />
            Guardar {{ BILLETERAS[datos.tipo] }}
          </BaseBoton>
        </div>
      </form>

      <p v-if="!habilitado && guardada('yape')?.con_clave" class="text-[11px] text-secundario">
        El servicio de pagos no está disponible en este momento: tus asistentes todavía no pueden
        pagar con tu Yape desde Deconsta.
      </p>
    </div>
  </TarjetaCuenta>
</template>
