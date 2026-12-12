<script setup lang="ts">
import { computed, onBeforeUnmount, onMounted, ref } from 'vue'
import { RouterLink } from 'vue-router'

import { api, signOut, token, type Series } from '../api'
import ShotEditor from './ShotEditor.vue'

type Box = [number, number, number, number]

interface Detection {
  id: number
  first: number
  elapsed_ms: number
  box: Box
  final_box: Box | null
  observations: number
  initial: boolean
  position: 'observed' | 'estimated' | 'unknown'
}

interface Report {
  last: number | null
  events: Detection[]
  frames: number
  checked: number
}

const props = defineProps<{ sessionId: string }>()
const base = `/sessions/${props.sessionId}`
const series = ref<Series[]>([])
const scope = ref('')
const report = ref<Report | null>(null)
const selected = ref(0)
const finalImage = ref('')
const firstImage = ref('')
const loading = ref(false)
const error = ref('')
const imageError = ref('')
const manual = ref(false)
const current = computed(() => report.value?.events[selected.value])

let generation = 0
let selection = 0
let active = true
let imageRequest: AbortController | null = null

function release(url: string) {
  if (url) URL.revokeObjectURL(url)
}

async function fetchImage(number: number, signal?: AbortSignal) {
  const bearer = token.value
  const resp = await fetch(`/api/v1${base}/review/frames/${number}`, {
    headers: { Authorization: `Bearer ${bearer}` },
    signal,
  })
  if (resp.status === 401 && bearer && token.value === bearer) signOut()
  if (!resp.ok) throw new Error(`Кадр ${number}: HTTP ${resp.status}`)
  return URL.createObjectURL(await resp.blob())
}

async function choose(index: number) {
  const event = report.value?.events[index]
  if (!event) return

  selected.value = index
  const attempt = ++selection
  imageRequest?.abort()
  imageRequest = new AbortController()

  release(firstImage.value)
  firstImage.value = ''
  imageError.value = ''

  try {
    const url = await fetchImage(event.first, imageRequest.signal)
    if (!active || attempt !== selection) {
      release(url)
      return
    }
    firstImage.value = url
  } catch (cause) {
    if (active && attempt === selection) {
      imageError.value = cause instanceof Error ? cause.message : 'Ошибка загрузки кадра.'
    }
  }
}

async function loadReport() {
  const attempt = ++generation
  ++selection
  imageRequest?.abort()
  loading.value = true
  error.value = ''
  imageError.value = ''
  report.value = null
  selected.value = 0

  release(finalImage.value)
  release(firstImage.value)
  finalImage.value = ''
  firstImage.value = ''

  try {
    const query = scope.value ? `?series_id=${encodeURIComponent(scope.value)}` : ''
    const result = await api<Report>(`${base}/review${query}`, { method: 'POST' })
    if (!active || attempt !== generation) return

    report.value = result
    if (result.last === null) return

    const url = await fetchImage(result.last)
    if (!active || attempt !== generation) {
      release(url)
      return
    }

    finalImage.value = url
    if (result.events.length) await choose(0)
  } catch (cause) {
    if (active && attempt === generation) {
      error.value = cause instanceof Error ? cause.message : 'Не удалось получить итог.'
    }
  } finally {
    if (active && attempt === generation) loading.value = false
  }
}

async function open() {
  try {
    series.value = (await api<Series[]>(`${base}/series`))
      .filter(item => item.status === 'completed')
  } catch (cause) {
    error.value = cause instanceof Error ? cause.message : 'Не удалось получить серии.'
    return
  }
  if (active) await loadReport()
}

function boxStyle(box: Box) {
  return {
    left: `${box[0] * 100}%`,
    top: `${box[1] * 100}%`,
    width: `${(box[2] - box[0]) * 100}%`,
    height: `${(box[3] - box[1]) * 100}%`,
  }
}

function label(event: Detection) {
  if (event.initial) return 'На первом кадре'
  if (event.observations === 1 || event.position === 'unknown') return 'Проверить'
  return 'Обнаружено'
}

onMounted(open)

onBeforeUnmount(() => {
  active = false
  imageRequest?.abort()
  release(finalImage.value)
  release(firstImage.value)
})
</script>

<template>
  <div class="d-flex flex-wrap justify-content-between gap-2 mb-3">
    <RouterLink to="/sessions" class="link-secondary">К списку сессий</RouterLink>
    <button class="btn btn-sm btn-outline-secondary" @click="manual = !manual">
      {{ manual ? 'К разбору записи' : 'Ручной редактор' }}
    </button>
  </div>

  <ShotEditor v-if="manual" :session-id="sessionId" />

  <section v-else>
    <div class="d-flex flex-wrap gap-3 align-items-center mb-3">
      <h1 class="h3 mb-0">Итог по записи</h1>
      <select
        v-model="scope"
        class="form-select w-auto"
        aria-label="Область разбора"
        :disabled="loading"
        @change="loadReport"
      >
        <option value="">Вся сессия</option>
        <option v-for="item in series" :key="item.id" :value="item.id">
          Серия {{ item.number }}
        </option>
      </select>
    </div>

    <div v-if="error" class="alert alert-secondary" role="alert">
      {{ error }}
      <button class="btn btn-sm btn-outline-secondary ms-2" @click="open">
        Повторить
      </button>
    </div>

    <p v-if="loading" role="status">Готовим результат распознавания…</p>

    <template v-else-if="report">
      <p v-if="!report.frames">В выбранной записи нет кадров.</p>

      <template v-else>
        <p class="text-body-secondary">
          Сохранено кадров: {{ report.frames }} · Проверено моделью: {{ report.checked }}
        </p>

        <div class="row g-3">
          <div class="col-12 col-lg-6">
            <section class="card card-body">
              <h2 class="h5">Итоговый кадр № {{ report.last }}</h2>

              <div v-if="finalImage" class="position-relative">
                <img :src="finalImage" alt="Итоговый кадр" class="w-100 d-block" />

                <template v-for="(event, index) in report.events" :key="event.id">
                  <button
                    v-if="event.final_box"
                    type="button"
                    class="position-absolute bg-transparent p-0 border"
                    :class="index === selected ? 'border-warning border-3' : 'border-white'"
                    :style="boxStyle(event.final_box)"
                    :aria-label="`Выбрать отметку ${event.id}`"
                    @click="choose(index)"
                  />
                </template>
              </div>

              <p v-if="current?.position === 'unknown'" class="small mt-2 mb-0">
                Положение выбранной отметки на итоговом кадре требует проверки.
              </p>
              <p v-else-if="current?.position === 'estimated'" class="small mt-2 mb-0">
                Положение перенесено с кадра обнаружения.
              </p>
            </section>
          </div>

          <div class="col-12 col-lg-6">
            <section class="card card-body">
              <h2 class="h5">
                {{ current ? `Первое обнаружение № ${current.id}` : 'Первое обнаружение' }}
              </h2>
              <p v-if="!current" class="mb-0">Модель не обнаружила пробоин.</p>
              <template v-else>
                <p class="small text-body-secondary">
                  Кадр {{ current.first }} · {{ (current.elapsed_ms / 1000).toFixed(2) }} с
                  от начала выбранной записи
                </p>

                <div v-if="firstImage" class="position-relative">
                  <img :src="firstImage" alt="Кадр первого обнаружения" class="w-100 d-block" />
                  <span
                    class="position-absolute border border-warning border-3 pe-none"
                    :style="boxStyle(current.box)"
                  ></span>
                </div>
                <p v-else-if="imageError" role="alert">
                  {{ imageError }}
                  <button class="btn btn-sm btn-outline-secondary" @click="choose(selected)">
                    Повторить
                  </button>
                </p>
                <p v-else role="status">Загружаем кадр…</p>
              </template>
            </section>
          </div>
        </div>

        <template v-if="report.events.length">
          <div class="d-flex flex-wrap gap-2 my-3">
            <button
              class="btn btn-outline-secondary"
              :disabled="selected === 0"
              @click="choose(selected - 1)"
            >
              Предыдущая
            </button>
            <button
              class="btn btn-outline-secondary"
              :disabled="selected + 1 >= report.events.length"
              @click="choose(selected + 1)"
            >
              Следующая
            </button>
          </div>

          <div class="table-responsive">
            <table class="table table-sm align-middle">
              <thead>
                <tr>
                  <th>Отметка</th>
                  <th>Первый кадр</th>
                  <th>Наблюдений</th>
                  <th>Состояние</th>
                </tr>
              </thead>
              <tbody>
                <tr
                  v-for="(event, index) in report.events"
                  :key="event.id"
                  :class="{ 'table-active': index === selected }"
                >
                  <td>
                    <button class="btn btn-sm btn-outline-secondary" @click="choose(index)">
                      № {{ event.id }}
                    </button>
                  </td>
                  <td>{{ event.first }}</td>
                  <td>{{ event.observations }}</td>
                  <td>{{ label(event) }}</td>
                </tr>
              </tbody>
            </table>
          </div>
        </template>
      </template>
    </template>
  </section>
</template>