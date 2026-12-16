<script setup lang="ts">
import { computed, onMounted, reactive, ref } from 'vue'
import { RouterLink, useRoute, useRouter } from 'vue-router'

import { useSesionStore } from '@/features/acceso/stores/sesion'
import { ErrorApi } from '@/shared/api/http'
import BaseAviso from '@/shared/components/BaseAviso.vue'
import BaseBoton from '@/shared/components/BaseBoton.vue'
import BaseCampo from '@/shared/components/BaseCampo.vue'
import BaseIcono from '@/shared/components/BaseIcono.vue'

import { consultarProveedor, editarProveedor, registrarProveedor } from '../api/proveedores'
import SelloCifrado from '../components/SelloCifrado.vue'
import SelectorBanco from '../components/SelectorBanco.vue'
import { BILLETERAS, MONEDAS, TIPOS_CUENTA, rucValido } from '../formato'
import type { DatosProveedor, Moneda, TipoBilletera, TipoCuenta } from '../types'

/** Registrar un proveedor o editar uno: sus datos, su contacto y cómo pagarle. */
const route = useRoute()
const router = useRouter()
const sesion = useSesionStore()

const id = computed(() => (route.params.id ? String(route.params.id) : null))
const datos = reactive<DatosProveedor>({
  razon_social: '',
  ruc: '',
  nombre_comercial: '',
  contacto: '',
  telefono: '',
  correo: '',
  direccion: '',
  mora_diaria: '',
  billetera: { tipo: '', numero: '' },
  cuenta: { banco: '', tipo: '', moneda: '', numero: '', cci: '' },
})
const errores = ref<Record<string, string>>({})
const aviso = ref<string | null>(null)
const enviando = ref(false)
const cargado = ref(!id.value)

const rucLimpio = computed(() => datos.ruc.replace(/\D/g, ''))
const avisoRuc = computed(() =>
  rucLimpio.value.length === 11 && !rucValido(rucLimpio.value)
    ? 'Ese RUC no cuadra con su dígito verificador.'
    : undefined,
)

function salir(error: unknown): boolean {
  if (error instanceof ErrorApi && error.codigo === 'NO_AUTENTICADO') {
    sesion.olvidar()
    void router.replace({ name: 'inicio-sesion' })
    return true
  }
  return false
}

onMounted(async () => {
  if (!id.value) return
  try {
    const p = await consultarProveedor(id.value)
    Object.assign(datos, {
      razon_social: p.razon_social,
      ruc: p.ruc,
      nombre_comercial: p.nombre_comercial ?? '',
      contacto: p.contacto ?? '',
      telefono: p.telefono ?? '',
      correo: p.correo ?? '',
      direccion: p.direccion ?? '',
      mora_diaria: p.mora_diaria ? `${Number(p.mora_diaria)}` : '',
      billetera: p.billetera ?? { tipo: '', numero: '' },
      cuenta: p.cuenta ? { ...p.cuenta, cci: p.cuenta.cci ?? '' } : datos.cuenta,
    })
    cargado.value = true
  } catch (error) {
    if (!salir(error)) aviso.value = 'No pudimos cargar el proveedor. Vuelve a intentarlo.'
  }
})

async function guardar() {
  if (enviando.value) return
  enviando.value = true
  errores.value = {}
  aviso.value = null
  try {
    const guardado = id.value
      ? await editarProveedor(id.value, { ...datos })
      : await registrarProveedor({ ...datos })
    void router.push({ name: 'proveedor', params: { id: guardado.id } })
  } catch (error) {
    if (salir(error)) return
    if (error instanceof ErrorApi && Object.keys(error.campos).length) {
      errores.value = error.campos
      aviso.value = error.message
    } else {
      aviso.value =
        error instanceof ErrorApi
          ? error.message
          : 'No pudimos guardar el proveedor. Revisa tu conexión.'
    }
  } finally {
    enviando.value = false
  }
}
</script>

<template>
  <section aria-labelledby="titulo-seccion" class="mx-auto max-w-[760px]">
    <nav aria-label="Ruta" class="mb-4 text-[12px] font-bold text-secundario">
      <ol class="flex items-center gap-1.5">
        <li>
          <RouterLink :to="{ name: 'proveedores' }" class="hover:text-acento hover:underline">
            Proveedores
          </RouterLink>
        </li>
        <li aria-hidden="true"><BaseIcono nombre="derecha" class="size-3.5" /></li>
        <li aria-current="page" class="text-tinta">
          {{ id ? 'Editar proveedor' : 'Registrar proveedor' }}
        </li>
      </ol>
    </nav>
    <h1
      id="titulo-seccion"
      tabindex="-1"
      class="mb-2 text-[26px] leading-tight font-extrabold tracking-[-0.03em] focus:outline-none sm:text-[32px]"
    >
      {{ id ? 'Editar proveedor' : 'Registrar proveedor' }}
    </h1>
    <p class="mb-5 text-[13px] text-secundario">
      Con su RUC, Deconsta reconocerá sus facturas al registrarlas. Los medios de pago son
      opcionales.
    </p>
    <SelloCifrado class="mb-5" />

    <BaseAviso v-if="aviso" tono="error" class="mb-5">{{ aviso }}</BaseAviso>

    <form v-if="cargado" novalidate class="flex flex-col gap-5" @submit.prevent="guardar">
      <fieldset class="rounded-[16px] border border-borde bg-white p-5 sm:p-6">
        <legend class="flex items-center gap-2 px-1 text-[15px] font-extrabold">
          <BaseIcono nombre="proveedor" class="size-4 text-acento" />
          Datos del proveedor
        </legend>
        <div class="mt-2 grid gap-x-4 sm:grid-cols-2">
          <BaseCampo
            v-model="datos.razon_social"
            etiqueta="Razón social"
            :maximo="120"
            :error="errores.razon_social"
            class="sm:col-span-2"
          />
          <BaseCampo
            v-model="datos.ruc"
            etiqueta="RUC"
            modo-entrada="numeric"
            :maximo="11"
            :error="errores.ruc"
            :aviso="avisoRuc"
          />
          <BaseCampo
            v-model="datos.nombre_comercial"
            etiqueta="Nombre comercial (opcional)"
            :maximo="120"
            :error="errores.nombre_comercial"
          />
        </div>
      </fieldset>

      <fieldset class="rounded-[16px] border border-borde bg-white p-5 sm:p-6">
        <legend class="flex items-center gap-2 px-1 text-[15px] font-extrabold">
          <BaseIcono nombre="persona" class="size-4 text-acento" />
          Contacto (opcional)
        </legend>
        <div class="mt-2 grid gap-x-4 sm:grid-cols-2">
          <BaseCampo v-model="datos.contacto" etiqueta="Persona de contacto" :maximo="80" />
          <BaseCampo
            v-model="datos.telefono"
            etiqueta="Teléfono"
            tipo="tel"
            modo-entrada="tel"
            :error="errores.telefono"
          />
          <BaseCampo
            v-model="datos.correo"
            etiqueta="Correo"
            tipo="email"
            modo-entrada="email"
            :error="errores.correo"
          />
          <BaseCampo v-model="datos.direccion" etiqueta="Dirección" :maximo="160" />
        </div>
      </fieldset>

      <fieldset class="rounded-[16px] border border-borde bg-white p-5 sm:p-6">
        <legend class="flex items-center gap-2 px-1 text-[15px] font-extrabold">
          <BaseIcono nombre="calendario" class="size-4 text-acento" />
          Mora por atraso (opcional)
        </legend>
        <div class="mt-2 sm:max-w-[260px]">
          <BaseCampo
            v-model="datos.mora_diaria"
            etiqueta="Mora diaria (%)"
            modo-entrada="decimal"
            :maximo="6"
            :error="errores.mora_diaria"
          />
        </div>
        <p class="mt-1 max-w-[62ch] text-[12px] text-secundario">
          Si cobra un porcentaje por cada día de atraso, como un banco, escríbelo. Lo propondremos
          al registrar sus deudas y se podrá cambiar para cada una.
        </p>
      </fieldset>

      <fieldset class="rounded-[16px] border border-borde bg-white p-5 sm:p-6">
        <legend class="flex items-center gap-2 px-1 text-[15px] font-extrabold">
          <BaseIcono nombre="billetera" class="size-4 text-acento" />
          Billetera digital (opcional)
        </legend>
        <div class="mt-3 flex gap-2" role="radiogroup" aria-label="Billetera">
          <label
            v-for="(nombre, tipo) in BILLETERAS"
            :key="tipo"
            class="inline-flex min-h-11 cursor-pointer items-center gap-2 rounded-[9px] border px-4 text-[13px] font-bold transition-colors"
            :class="
              datos.billetera.tipo === tipo
                ? 'border-acento bg-acento-suave text-acento'
                : 'border-borde bg-white text-secundario hover:border-acento'
            "
          >
            <input
              v-model="datos.billetera.tipo"
              type="radio"
              :value="tipo as TipoBilletera"
              class="sr-only"
            />
            {{ nombre }}
          </label>
        </div>
        <p v-if="errores['billetera.tipo']" class="mt-1 text-[12px] text-error">
          {{ errores['billetera.tipo'] }}
        </p>
        <BaseCampo
          v-model="datos.billetera.numero"
          etiqueta="Celular afiliado"
          tipo="tel"
          modo-entrada="numeric"
          prefijo="+51"
          :maximo="11"
          :error="errores['billetera.numero']"
          class="mt-3 sm:max-w-[320px]"
        />
      </fieldset>

      <fieldset class="rounded-[16px] border border-borde bg-white p-5 sm:p-6">
        <legend class="flex items-center gap-2 px-1 text-[15px] font-extrabold">
          <BaseIcono nombre="banco" class="size-4 text-acento" />
          Cuenta bancaria (opcional)
        </legend>
        <div class="mt-2 grid gap-x-4 sm:grid-cols-2">
          <SelectorBanco v-model="datos.cuenta.banco" :error="errores['cuenta.banco']" />
          <div class="grid grid-cols-2 gap-x-3">
            <label class="mb-4 flex flex-col gap-1.5 text-[12px] font-bold">
              Tipo
              <select
                v-model="datos.cuenta.tipo"
                class="min-h-11 rounded-[7px] border border-control bg-white px-2 text-[14px] font-normal"
                :class="errores['cuenta.tipo'] ? 'border-error' : ''"
              >
                <option value="">Elige</option>
                <option v-for="(n, t) in TIPOS_CUENTA" :key="t" :value="t as TipoCuenta">
                  {{ n }}
                </option>
              </select>
            </label>
            <label class="mb-4 flex flex-col gap-1.5 text-[12px] font-bold">
              Moneda
              <select
                v-model="datos.cuenta.moneda"
                class="min-h-11 rounded-[7px] border border-control bg-white px-2 text-[14px] font-normal"
                :class="errores['cuenta.moneda'] ? 'border-error' : ''"
              >
                <option value="">Elige</option>
                <option v-for="(n, m) in MONEDAS" :key="m" :value="m as Moneda">{{ n }}</option>
              </select>
            </label>
          </div>
          <BaseCampo
            v-model="datos.cuenta.numero"
            etiqueta="Número de cuenta"
            modo-entrada="numeric"
            :maximo="24"
            :error="errores['cuenta.numero']"
          />
          <BaseCampo
            v-model="datos.cuenta.cci"
            etiqueta="CCI (opcional)"
            modo-entrada="numeric"
            :maximo="24"
            :error="errores['cuenta.cci']"
            ayuda="Código de cuenta interbancario: 20 dígitos."
          />
        </div>
      </fieldset>

      <div class="flex flex-col-reverse gap-2 sm:flex-row sm:justify-end">
        <RouterLink
          :to="id ? { name: 'proveedor', params: { id } } : { name: 'proveedores' }"
          class="inline-flex min-h-11 items-center justify-center rounded-[9px] px-4 text-[13px] font-bold text-acento hover:bg-acento-suave"
        >
          Cancelar
        </RouterLink>
        <BaseBoton tipo="submit" :cargando="enviando">
          <BaseIcono nombre="candado" class="size-4" />
          {{ id ? 'Guardar cambios' : 'Registrar proveedor' }}
        </BaseBoton>
      </div>
    </form>
  </section>
</template>
