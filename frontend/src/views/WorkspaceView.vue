<script setup lang="ts">
import { computed, onBeforeUnmount, onMounted, ref } from 'vue'
import { RouterLink } from 'vue-router'

import { api, signOut, statusName, token, type Session } from '../api'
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
  calculated_at: string
  metrics: SessionMetrics
}

type MetricsState = 'loading' | 'ready' | 'empty' | 'error'

const props = defineProps<{ id: string }>()
const sessionPath = `/sessions/${props.id}`

const session = ref<Session | null>(null)
const { busy, error, run } = useTask()

const snapshot = ref<MetricsSnapshot | null>(null)
const metricsState = ref<MetricsState>('loading')
const metricsError = ref('')
const metricsController = new AbortController()

const editable = computed(() =>
  session.value?.status === 'created' ||
  session.value?.status === 'processing',
)

const format = new Intl.NumberFormat('ru-RU', {
  maximumFractionDigits: 2,
})

const metricRows = computed(() => {
  const metrics = snapshot.value?.metrics
  if (!metrics) return []

  const mm = (value: number) => `${format.format(value)} мм`

  return [
    { label: 'Учтено попаданий', value: String(metrics.shot_count) },
    { label: 'СТП по X', value: mm(metrics.mean_x_mm) },
    { label: 'СТП по Y', value: mm(metrics.mean_y_mm) },
    {
      label: 'Максимальное расстояние между попаданиями (ES)',
      value: mm(metrics.extreme_spread_mm),
    },
    { label: 'Радиус R50', value: mm(metrics.r50_mm) },
    { label: 'Средний радиус', value: mm(metrics.mean_radius_mm) },
  ]
})

let statusTimer: number | undefined
let disposed = false

async function loadMetrics() {
  metricsState.value = 'loading'
  metricsError.value = ''
  snapshot.value = null

  const bearer = token.value

  try {
    const response = await fetch(`/api/v1${sessionPath}/metrics`, {
      headers: { Authorization: `Bearer ${bearer}` },
      signal: metricsController.signal,
    })

    if (response.status === 401) {
      if (bearer && token.value === bearer) signOut()
      throw new Error('Срок входа истёк. Войдите снова.')
    }

    if (!response.ok) {
      const payload = await response.json().catch(() => null)

      if (
        response.status === 404 &&
        payload?.detail?.code === 'metrics_not_available'
      ) {
        if (!disposed) metricsState.value = 'empty'
        return
      }

      throw new Error(`Не удалось загрузить результаты (HTTP ${response.status}).`)
    }

    const result: MetricsSnapshot = await response.json()
    if (disposed) return

    snapshot.value = result
    metricsState.value = 'ready'
  } catch (cause) {
    if (disposed) return

    metricsState.value = 'error'
    metricsError.value = cause instanceof TypeError
      ? 'Нет связи с сервером.'
      : cause instanceof Error
        ? cause.message
        : 'Не удалось загрузить результаты.'
  }
}

function applySession(current: Session) {
  if (disposed) return

  session.value = current
  if (current.status === 'completed') void loadMetrics()
}

function scheduleStatusCheck() {
  window.clearTimeout(statusTimer)
  if (disposed || session.value?.status !== 'created') return

  // CameraPanel самостоятельно вызывает /start после калибровки.
  // Опрос нужен только до первого подтверждённого запуска.
  statusTimer = window.setTimeout(async () => {
    try {
      const current = await api<Session>(sessionPath)
      if (session.value?.status === 'created') applySession(current)
    } catch {
      // При временном обрыве повторим проверку, сохранив предпросмотр.
    } finally {
      scheduleStatusCheck()
    }
  }, 2000)
}

function load() {
  void run(async () => {
    applySession(await api<Session>(sessionPath))
    scheduleStatusCheck()
  })
}

function finishSession() {
  void run(async () => {
    const completed = await api<Session>(`${sessionPath}/finish`, {
      method: 'POST',
    })
    applySession(completed)
  })
}

onMounted(load)

onBeforeUnmount(() => {
  disposed = true
  window.clearTimeout(statusTimer)
  metricsController.abort()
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
    <div class="my-3 d-flex flex-wrap justify-content-between align-items-center gap-3">
      <div>
        <h1 class="h3 mb-1 text-break">{{ session.name }}</h1>
        <p class="mb-0 text-body-secondary" aria-live="polite">
          Сессия · {{ statusName(session.status) }}
        </p>
      </div>

      <button
        v-if="session.status === 'processing'"
        type="button"
        class="btn btn-outline-dark"
        :disabled="busy"
        @click="finishSession"
      >
        Завершить сессию
      </button>

      <RouterLink
        v-if="session.status === 'completed'"
        :to="{ name: 'sessions', query: { review: session.id } }"
        class="btn btn-outline-dark"
      >
        Редактировать попадания
      </RouterLink>
    </div>

    <section v-if="session.status === 'completed'" class="card card-body">
      <h2 class="h5 mb-3">Результаты сессии</h2>

      <p v-if="metricsState === 'loading'" class="mb-0" role="status">
        Загружаем результаты…
      </p>

      <p v-else-if="metricsState === 'empty'" class="mb-0 text-body-secondary">
        Для этой сессии пока нет рассчитанных показателей.
      </p>

      <div v-else-if="metricsState === 'error'">
        <p class="mb-2" role="alert">{{ metricsError }}</p>
        <button
          type="button"
          class="btn btn-outline-secondary"
          @click="loadMetrics"
        >
          Повторить загрузку
        </button>
      </div>

      <template v-else-if="snapshot">
        <table class="table table-sm align-middle mb-2">
          <caption class="visually-hidden">Показатели сессии</caption>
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
  </template>
</template>