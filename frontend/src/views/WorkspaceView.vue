<script setup lang="ts">
import { computed, onBeforeUnmount, onMounted, ref } from 'vue'
import { RouterLink } from 'vue-router'

import { api, signOut, statusName, token, type Series, type Session } from '../api'
import CameraPanel from '../components/CameraPanel.vue'
import { useTask } from '../useTask'

interface SessionMetrics {
  shot_count: number
  mean_x_mm: number
  mean_y_mm: number
  extreme_spread_mm: number
  r50_mm: number
  mean_radius_mm: number
}

interface MetricsSnapshot {
  revision: number
  calculated_at: string
  metrics: SessionMetrics
}

type MetricsState = 'loading' | 'ready' | 'empty' | 'error'

const props = defineProps<{ id: string }>()
const sessionPath = `/sessions/${props.id}`

const session = ref<Session | null>(null)
const series = ref<Series[]>([])
const selectedId = ref('')
const { busy, error, run } = useTask()

const snapshot = ref<MetricsSnapshot | null>(null)
const metricsState = ref<MetricsState>('loading')
const metricsError = ref('')

const selected = computed(() =>
  series.value.find(item => item.id === selectedId.value),
)

const editable = computed(() =>
  session.value?.status === 'created' || session.value?.status === 'processing',
)

const processing = computed(() => session.value?.status === 'processing')

const hasActiveSeries = computed(() =>
  series.value.some(item => item.status === 'active'),
)

const hasUnfinishedSeries = computed(() =>
  series.value.some(item => item.status === 'created' || item.status === 'active'),
)

const numberFormat = new Intl.NumberFormat('ru-RU', {
  maximumFractionDigits: 2,
})

const metricRows = computed(() => {
  const m = snapshot.value?.metrics
  if (!m) return []

  const mm = (value: number) => `${numberFormat.format(value)} мм`

  return [
    { label: 'Учтено попаданий', value: String(m.shot_count) },
    { label: 'СТП по X', value: mm(m.mean_x_mm) },
    { label: 'СТП по Y', value: mm(m.mean_y_mm) },
    { label: 'Максимальное расстояние между попаданиями (ES)', value: mm(m.extreme_spread_mm) },
    { label: 'Радиус R50', value: mm(m.r50_mm) },
    { label: 'Средний радиус', value: mm(m.mean_radius_mm) },
  ]
})

let statusTimer: number | undefined
let disposed = false
let metricsRequest: AbortController | null = null

function scheduleStatusCheck() {
  window.clearTimeout(statusTimer)

  // CameraPanel запускает сессию после подготовки источника и калибровки.
  if (disposed || session.value?.status !== 'created') return

  statusTimer = window.setTimeout(async () => {
    try {
      const current = await api<Session>(sessionPath)
      if (!disposed && session.value?.status === 'created') {
        session.value = current
        if (current.status === 'completed') void loadMetrics()
      }
    } catch {
      // После кратковременного обрыва повторяем проверку.
    } finally {
      scheduleStatusCheck()
    }
  }, 2000)
}

async function loadMetrics() {
  metricsRequest?.abort()
  const request = new AbortController()
  metricsRequest = request

  metricsState.value = 'loading'
  metricsError.value = ''
  snapshot.value = null

  const bearer = token.value

  try {
    // Здесь нужен код ошибки из detail: API использует 404 и для
    // отсутствующей сессии, и для существующей сессии без расчёта.
    const response = await fetch(`/api/v1${sessionPath}/metrics`, {
      headers: { Authorization: `Bearer ${bearer}` },
      signal: request.signal,
    })

    if (response.status === 401) {
      if (bearer && token.value === bearer) signOut()
      throw new Error('Срок входа истёк. Войдите снова.')
    }

    if (!response.ok) {
      const payload = await response.json().catch(() => null)

      if (response.status === 404 && payload?.detail?.code === 'metrics_not_available') {
        if (!request.signal.aborted) metricsState.value = 'empty'
        return
      }

      throw new Error(`Не удалось загрузить результаты сессии (HTTP ${response.status}).`)
    }

    const result: MetricsSnapshot = await response.json()
    if (request.signal.aborted) return

    snapshot.value = result
    metricsState.value = 'ready'
  } catch (cause) {
    if (request.signal.aborted) return

    metricsState.value = 'error'
    metricsError.value = cause instanceof TypeError
      ? 'Нет связи с сервером. Проверьте подключение и повторите.'
      : cause instanceof Error ? cause.message : 'Не удалось загрузить результаты.'
  } finally {
    if (metricsRequest === request) metricsRequest = null
  }
}

function load() {
  void run(async () => {
    const [current, list] = await Promise.all([
      api<Session>(sessionPath),
      api<Series[]>(`${sessionPath}/series`),
    ])

    if (disposed) return

    session.value = current
    series.value = list
    selectedId.value =
      list.find(item => item.status === 'active')?.id ?? list[0]?.id ?? ''

    if (current.status === 'completed') void loadMetrics()
    scheduleStatusCheck()
  })
}

function createSeries() {
  void run(async () => {
    const created = await api<Series>(`${sessionPath}/series`, {
      method: 'POST',
      body: {},
    })

    series.value.push(created)
    selectedId.value = created.id
  })
}

function changeSeries(action: 'start' | 'finish' | 'cancel') {
  const item = selected.value
  if (!item) return

  void run(async () => {
    const updated = await api<Series>(`/series/${item.id}/${action}`, {
      method: 'POST',
    })

    series.value = series.value.map(entry =>
      entry.id === updated.id ? updated : entry,
    )
  })
}

function finishSession() {
  void run(async () => {
    const completed = await api<Session>(`${sessionPath}/finish`, {
      method: 'POST',
    })

    if (disposed) return

    session.value = completed
    window.clearTimeout(statusTimer)
    void loadMetrics()
  })
}

onMounted(load)

onBeforeUnmount(() => {
  disposed = true
  window.clearTimeout(statusTimer)
  metricsRequest?.abort()
})
</script>

<template>
  <RouterLink to="/sessions" class="link-secondary">
    К списку сессий
  </RouterLink>

  <p v-if="error" class="alert alert-secondary mt-3" role="alert">
    {{ error }}
  </p>

  <template v-if="!session">
    <p v-if="busy" class="mt-3" role="status">Открываем сессию…</p>
    <button
      v-else
      type="button"
      class="btn btn-outline-secondary d-block mt-3"
      @click="load"
    >
      Повторить
    </button>
  </template>

  <template v-else>
    <div class="my-3 d-flex flex-wrap align-items-center justify-content-between gap-3">
      <div>
        <h1 class="h3 mb-1 text-break">{{ session.name }}</h1>
        <p class="text-body-secondary mb-0" aria-live="polite">
          Сессия · {{ statusName(session.status) }}
        </p>
      </div>

      <button
        v-if="processing"
        type="button"
        class="btn btn-outline-dark"
        :disabled="busy || hasUnfinishedSeries"
        @click="finishSession"
      >
        Завершить сессию
      </button>
    </div>

    <div class="row g-3">
      <div class="col-12 col-lg-8">
        <section v-if="session.status === 'completed'" class="card card-body">
          <h2 class="h5 mb-3">Результаты сессии</h2>

          <p v-if="metricsState === 'loading'" class="mb-0" role="status">
            Загружаем результаты…
          </p>

          <p v-else-if="metricsState === 'empty'" class="text-body-secondary mb-0">
            Для этой сессии пока нет рассчитанных показателей.
          </p>

          <div v-else-if="metricsState === 'error'">
            <p class="mb-2" role="alert">{{ metricsError }}</p>
            <button type="button" class="btn btn-outline-secondary" @click="loadMetrics">
              Повторить загрузку
            </button>
          </div>

          <template v-else-if="snapshot">
            <table class="table table-sm align-middle mb-2">
              <caption class="visually-hidden">Показатели завершённой сессии</caption>
              <tbody>
                <tr v-for="row in metricRows" :key="row.label">
                  <th scope="row" class="fw-normal">{{ row.label }}</th>
                  <td class="text-end text-nowrap">{{ row.value }}</td>
                </tr>
              </tbody>
            </table>

            <p class="small text-body-secondary mb-0">
              Время расчёта · {{ new Date(snapshot.calculated_at).toLocaleString('ru-RU') }}
            </p>
          </template>
        </section>

        <CameraPanel
          v-else-if="session.source_type === 'browser' && editable"
          :session-id="session.id"
        />

        <section v-else class="card card-body">
          <h2 class="h5">Источник</h2>
          <p class="mb-0">
            {{ editable ? 'Для этой сессии выбран другой источник.' : 'Сессия закрыта.' }}
          </p>
        </section>
      </div>

      <div class="col-12 col-lg-4">
        <section class="card card-body gap-3">
          <div class="d-flex flex-wrap align-items-center justify-content-between gap-2">
            <h2 class="h5 mb-0">Серии</h2>
            <button
              v-if="editable"
              type="button"
              class="btn btn-sm btn-outline-secondary"
              :disabled="busy"
              @click="createSeries"
            >
              Добавить серию
            </button>
          </div>

          <p v-if="!series.length" class="text-body-secondary mb-0">
            В этой сессии пока нет серий.
          </p>

          <ul v-else-if="!editable" class="list-group list-group-flush">
            <li
              v-for="item in series"
              :key="item.id"
              class="list-group-item px-0 d-flex flex-wrap justify-content-between gap-2"
            >
              <span>Серия {{ item.number }}</span>
              <span class="text-body-secondary">{{ statusName(item.status) }}</span>
            </li>
          </ul>

          <template v-else>
            <label>
              Выбранная серия
              <select v-model="selectedId" class="form-select mt-1" :disabled="busy">
                <option v-for="item in series" :key="item.id" :value="item.id">
                  Серия {{ item.number }} · {{ statusName(item.status) }}
                </option>
              </select>
            </label>

            <div v-if="selected" class="d-flex flex-wrap gap-2">
              <button
                v-if="selected.status === 'created'"
                type="button"
                class="btn btn-dark"
                :disabled="busy || !processing || hasActiveSeries"
                @click="changeSeries('start')"
              >
                Начать серию
              </button>

              <button
                v-if="selected.status === 'active'"
                type="button"
                class="btn btn-dark"
                :disabled="busy || !processing"
                @click="changeSeries('finish')"
              >
                Завершить серию
              </button>

              <button
                v-if="selected.status === 'created' || selected.status === 'active'"
                type="button"
                class="btn btn-outline-secondary"
                :disabled="busy"
                @click="changeSeries('cancel')"
              >
                Отменить серию
              </button>
            </div>

            <p
              v-if="session.status === 'created' && selected?.status === 'created'"
              class="small text-body-secondary mb-0"
            >
              Начать серию можно после запуска сессии.
            </p>
            <p
              v-else-if="processing && hasUnfinishedSeries"
              class="small text-body-secondary mb-0"
            >
              Чтобы закрыть сессию, завершите или отмените все открытые серии.
            </p>
          </template>
        </section>
      </div>
    </div>
  </template>
</template>