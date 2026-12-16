<script setup lang="ts">
import { computed, onMounted, reactive, ref } from 'vue'

import TarjetaCuenta from '@/features/cuenta/components/TarjetaCuenta.vue'
import { ErrorApi } from '@/shared/api/http'
import BaseAviso from '@/shared/components/BaseAviso.vue'
import BaseBoton from '@/shared/components/BaseBoton.vue'
import BaseCampo from '@/shared/components/BaseCampo.vue'
import BaseIcono from '@/shared/components/BaseIcono.vue'

import { consultarCuentaPago, eliminarCuentaPago, registrarCuentaPago } from '../api/proveedores'
import { BANCOS_GERENTE, MONEDAS, TIPOS_CUENTA, esBcp } from '../formato'
import SelectorBanco from './SelectorBanco.vue'
import type { CuentaPago, Moneda, TipoCuenta } from '../types'

/**
 * La cuenta bancaria del gerente: viaja en un sobre y se guarda cifrada. Si es del BCP, con su clave
 * de internet sus asistentes pagan por transferencia desde Deconsta, en la PC donde está conectado
 * su celular. La clave nunca se muestra. Al guardar una cuenta del BCP, el servicio de pagos
 * verifica que esté a nombre del gerente: mientras, «Estamos verificando…».
 */
const cuenta = ref<CuentaPago | null>(null)
const cargada = ref(false)
const editando = ref(false)
const fallo = ref<string | null>(null)
const exito = ref<string | null>(null)
const datos = reactive({
  banco: '',
  tipo: '' as TipoCuenta | '',
  moneda: 'PEN' as Moneda | '',
  numero: '',
  cci: '',
  clave: '',
})
const errores = ref<Record<string, string>>({})
const enviando = ref(false)
const quitando = ref(false)

const formulario = computed(() => cargada.value && (!cuenta.value || editando.value))
const delBcp = computed(() => esBcp(datos.banco))
/** La clave guardada se conserva si sigue siendo del BCP. */
const conClave = computed(() => Boolean(cuenta.value?.con_clave && esBcp(cuenta.value.banco)))

function escribirClave(valor: string) {
  datos.clave = valor.replace(/\D/g, '').slice(0, 6)
}

function mensaje(causa: unknown, otro: string) {
  return causa instanceof ErrorApi ? causa.message : otro
}

async function cargar() {
  try {
    cuenta.value = (await consultarCuentaPago()).cuenta
    cargada.value = true
  } catch (causa) {
    fallo.value = mensaje(causa, 'No pudimos cargar tu cuenta bancaria.')
  }
}

function editar() {
  const actual = cuenta.value
  Object.assign(datos, {
    banco: actual?.banco ?? '',
    tipo: actual?.tipo ?? '',
    moneda: actual?.moneda ?? 'PEN',
    numero: actual?.numero ?? '',
    cci: actual?.cci ?? '',
    clave: '',
  })
  errores.value = {}
  exito.value = null
  editando.value = true
}

async function guardar() {
  if (enviando.value) return
  enviando.value = true
  errores.value = {}
  fallo.value = null
  try {
    const { clave, ...resto } = datos
    cuenta.value = (
      await registrarCuentaPago({ ...resto, ...(clave && delBcp.value ? { clave } : {}) })
    ).cuenta
    editando.value = false
    exito.value = cuenta.value.verificada
      ? 'Verificamos que la cuenta está a tu nombre y la guardamos.'
      : 'Cuenta guardada.'
  } catch (causa) {
    if (causa instanceof ErrorApi && Object.keys(causa.campos).length) errores.value = causa.campos
    else fallo.value = mensaje(causa, 'No pudimos guardar la cuenta.')
  } finally {
    // La clave no se queda en la memoria del formulario.
    datos.clave = ''
    enviando.value = false
  }
}

async function quitar() {
  quitando.value = true
  try {
    await eliminarCuentaPago()
    cuenta.value = null
    exito.value = 'Quitaste tu cuenta bancaria.'
  } catch (causa) {
    fallo.value = mensaje(causa, 'No pudimos quitar la cuenta.')
  } finally {
    quitando.value = false
  }
}

onMounted(cargar)
</script>

<template>
  <TarjetaCuenta
    titulo="Cuenta bancaria"
    descripcion="La cuenta desde la que pagas a tus proveedores por transferencia."
    :cargando="!cargada && !fallo"
    compacta
  >
    <div class="flex flex-col gap-3">
      <BaseAviso v-if="fallo" tono="error">{{ fallo }}</BaseAviso>
      <BaseAviso v-if="exito" tono="exito">{{ exito }}</BaseAviso>

      <div v-if="cuenta && !editando" class="flex flex-wrap items-center gap-3">
        <span
          aria-hidden="true"
          class="grid size-9 shrink-0 place-items-center rounded-[10px] bg-acento-suave text-acento"
        >
          <BaseIcono nombre="banco" class="size-4" />
        </span>
        <dl class="min-w-0 flex-1 text-[13px]">
          <dt class="sr-only">Banco</dt>
          <dd class="font-bold">
            {{ cuenta.banco }} · {{ TIPOS_CUENTA[cuenta.tipo] }} en {{ MONEDAS[cuenta.moneda] }}
          </dd>
          <dt class="sr-only">Número</dt>
          <dd class="text-secundario tabular-nums">N.º {{ cuenta.numero }}</dd>
          <template v-if="cuenta.cci">
            <dt class="sr-only">CCI</dt>
            <dd class="text-[12px] text-secundario tabular-nums">CCI {{ cuenta.cci }}</dd>
          </template>
          <dd v-if="cuenta.verificada" class="text-[12px] font-bold text-exito">
            Verificada a tu nombre
          </dd>
          <template v-if="esBcp(cuenta.banco)">
            <dt class="sr-only">Clave de internet</dt>
            <dd v-if="cuenta.con_clave" class="text-[12px] text-secundario">
              Con clave de internet: tus asistentes pagan por transferencia.
            </dd>
            <dd v-else class="text-[12px] font-bold text-aviso">Sin clave de internet</dd>
          </template>
        </dl>
        <div class="flex gap-1">
          <BaseBoton variante="discreto" @click="editar">
            <BaseIcono nombre="lapiz" class="size-4" />
            <span class="sr-only sm:not-sr-only">Editar</span>
          </BaseBoton>
          <BaseBoton variante="discreto" :cargando="quitando" @click="quitar">
            <BaseIcono nombre="cerrar" class="size-4" />
            <span class="sr-only sm:not-sr-only">Quitar</span>
          </BaseBoton>
        </div>
      </div>

      <form
        v-if="formulario"
        novalidate
        autocomplete="off"
        class="grid gap-x-3 sm:grid-cols-2"
        @submit.prevent="guardar"
      >
        <SelectorBanco v-model="datos.banco" :entidades="BANCOS_GERENTE" :error="errores.banco" />
        <div class="grid grid-cols-2 gap-x-3">
          <label class="mb-4 flex flex-col gap-1.5 text-[12px] font-bold">
            Tipo
            <select
              v-model="datos.tipo"
              class="min-h-11 rounded-[7px] border border-control bg-white px-2 text-[14px] font-normal"
              :class="errores.tipo ? 'border-error' : ''"
            >
              <option value="">Elige</option>
              <option v-for="(n, t) in TIPOS_CUENTA" :key="t" :value="t">{{ n }}</option>
            </select>
          </label>
          <label class="mb-4 flex flex-col gap-1.5 text-[12px] font-bold">
            Moneda
            <select
              v-model="datos.moneda"
              class="min-h-11 rounded-[7px] border border-control bg-white px-2 text-[14px] font-normal"
              :class="errores.moneda ? 'border-error' : ''"
            >
              <option v-for="(n, m) in MONEDAS" :key="m" :value="m">{{ n }}</option>
            </select>
          </label>
        </div>
        <BaseCampo
          v-model="datos.numero"
          etiqueta="Número de cuenta"
          modo-entrada="numeric"
          :maximo="24"
          :error="errores.numero"
        />
        <BaseCampo
          v-model="datos.cci"
          etiqueta="CCI (opcional)"
          modo-entrada="numeric"
          :maximo="24"
          :error="errores.cci"
        />
        <BaseCampo
          v-if="delBcp"
          :model-value="datos.clave"
          etiqueta="Clave de internet del BCP"
          tipo="password"
          modo-entrada="numeric"
          autocompletar="off"
          :maximo="6"
          :error="errores.clave"
          :ayuda="
            conClave
              ? 'Déjala vacía para conservar la guardada.'
              : 'Los 6 dígitos con los que entras a la app del BCP.'
          "
          @update:model-value="escribirClave"
        />
        <p
          v-if="errores.tipo || errores.moneda"
          class="-mt-2 mb-3 text-[12px] text-error sm:col-span-2"
        >
          {{ errores.tipo ?? errores.moneda }}
        </p>
        <p
          v-if="enviando && delBcp"
          role="status"
          class="flex items-center gap-2 rounded-[7px] bg-acento-suave px-3 py-2 text-[12px] font-bold text-acento sm:col-span-2"
        >
          <span
            aria-hidden="true"
            class="size-3.5 shrink-0 animate-girar rounded-full border-2 border-current border-t-transparent"
          />
          Estamos verificando que la cuenta esté a tu nombre.
        </p>
        <div class="flex flex-col-reverse gap-2 sm:col-span-2 sm:flex-row sm:justify-end">
          <BaseBoton
            v-if="cuenta"
            variante="discreto"
            :deshabilitado="enviando"
            @click="editando = false"
          >
            Cancelar
          </BaseBoton>
          <BaseBoton tipo="submit" :cargando="enviando">
            <BaseIcono nombre="candado" class="size-4" />
            Guardar cuenta
          </BaseBoton>
        </div>
      </form>
    </div>
  </TarjetaCuenta>
</template>
