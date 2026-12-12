<script setup lang="ts">
import { computed, onMounted, ref } from 'vue'
import { RouterLink } from 'vue-router'

import { api, signOut, token, type Series, type Session } from '../api'
import { useTask } from '../useTask'

type ShotStatus = 'active' | 'false'

interface Shot {
  id: string
  shot_number: number
  x_mm: string | number
  y_mm: string | number
  status: ShotStatus
  is_double_hit: boolean
}

interface ShotChanges {
  x_mm?: string
  y_mm?: string
  status?: ShotStatus
  is_double_hit?: boolean
}

const props = defineProps<{ sessionId: string }>()

const session = ref<Session | null>(null)
const series = ref<Series[]>([])
const selectedId = ref('')
const shots = ref<Shot[]>([])
const shotsLoaded = ref(false)

const editing = ref<Shot | null>(null)
const x = ref('')
const y = ref('')
const included = ref(true)
const doubleHit = ref(false)
const notice = ref('')

const { busy, error, run } = useTask()

const completedSeries = computed(() =>
  series.value.filter(item => item.status === 'completed'),
)

async function readShots(id: string) {
  shotsLoaded.value = false
  shots.value = []
  editing.value = null

  shots.value = await api<Shot[]>(
    `/series/${id}/shots?include_false=true`,
  )
  shotsLoaded.value = true
}

function load() {
  void run(async () => {
    const path = `/sessions/${props.sessionId}`
    const [current, list] = await Promise.all([
      api<Session>(path),
      api<Series[]>(`${path}/series`),
    ])

    session.value = current
    series.value = list

    if (current.status !== 'completed') return

    selectedId.value = completedSeries.value[0]?.id ?? ''
    if (selectedId.value) await readShots(selectedId.value)
  })
}

function selectSeries(event: Event) {
  const id = (event.target as HTMLSelectElement).value
  selectedId.value = id
  notice.value = ''
  void run(() => readShots(id))
}

function edit(shot: Shot) {
  editing.value = shot
  x.value = String(shot.x_mm)
  y.value = String(shot.y_mm)
  included.value = shot.status === 'active'
  doubleHit.value = shot.is_double_hit
  error.value = ''
  notice.value = ''
}

function coordinate(raw: string): string {
  const value = raw.trim().replace(',', '.')

  // Формат совпадает с серверной схемой Decimal(12, 4).
  if (!/^[+-]?\d{1,8}(?:\.\d{1,4})?$/.test(value)) {
    throw new Error(
      'Введите координаты в миллиметрах: до 8 цифр перед запятой и до 4 после.',
    )
  }
  return value
}

async function patchShot(seriesId: string, shotId: string, changes: ShotChanges) {
  // Общая функция api() проекта пока поддерживает только GET и POST.
  const bearer = token.value
  let response: Response

  try {
    response = await fetch(`/api/v1/series/${seriesId}/shots/${shotId}`, {
      method: 'PATCH',
      headers: {
        Authorization: `Bearer ${bearer}`,
        'Content-Type': 'application/json',
      },
      body: JSON.stringify(changes),
    })
  } catch {
    throw new Error('Нет связи с сервером. Проверьте подключение и повторите.')
  }

  if (response.status === 401) {
    if (bearer && token.value === bearer) signOut()
    throw new Error('Срок входа истёк. Войдите снова.')
  }
  if (response.status === 404) throw new Error('Серия или попадание не найдены.')
  if (response.status === 409) throw new Error('Сервер отклонил изменение в текущем состоянии серии.')
  if (response.status === 422) throw new Error('Проверьте значения полей.')
  if (!response.ok) throw new Error(`Ошибка сохранения (HTTP ${response.status}).`)

  return await response.json() as Shot
}

function save() {
  const shot = editing.value
  if (!shot) return

  void run(async () => {
    const nextX = coordinate(x.value)
    const nextY = coordinate(y.value)
    const status: ShotStatus = included.value ? 'active' : 'false'
    const changes: ShotChanges = {}

    if (Number(nextX) !== Number(shot.x_mm)) changes.x_mm = nextX
    if (Number(nextY) !== Number(shot.y_mm)) changes.y_mm = nextY
    if (status !== shot.status) changes.status = status
    if (doubleHit.value !== shot.is_double_hit) {
      changes.is_double_hit = doubleHit.value
    }

    if (Object.keys(changes).length === 0) {
      editing.value = null
      notice.value = 'Изменений нет.'
      return
    }

    const updated = await patchShot(selectedId.value, shot.id, changes)
    shots.value = shots.value.map(item => item.id === updated.id ? updated : item)
    editing.value = null
    notice.value = `Изменения попадания № ${updated.shot_number} сохранены.`
  })
}

onMounted(load)
</script>

<template>
  <RouterLink to="/sessions" class="link-secondary">К списку сессий</RouterLink>

  <div class="my-3 d-flex flex-wrap justify-content-between align-items-center gap-2">
    <div>
      <h1 class="h3 mb-1">Редактор попаданий</h1>
      <p v-if="session" class="mb-0 text-body-secondary text-break">
        {{ session.name }}
      </p>
    </div>

    <RouterLink
      v-if="session?.status === 'completed'"
      :to="{ name: 'workspace', params: { id: session.id } }"
      class="btn btn-outline-secondary"
    >
      Результаты сессии
    </RouterLink>
  </div>

  <p v-if="error" class="alert alert-secondary" role="alert">{{ error }}</p>
  <p v-if="notice" class="small text-body-secondary" role="status">{{ notice }}</p>

  <template v-if="!session">
    <p v-if="busy" role="status">Загружаем сессию…</p>
    <button v-else class="btn btn-outline-secondary" @click="load">
      Повторить загрузку
    </button>
  </template>

  <p v-else-if="session.status !== 'completed'" class="text-body-secondary">
    Редактор доступен после завершения сессии.
  </p>

  <p v-else-if="!completedSeries.length" class="text-body-secondary">
    В этой сессии нет завершённых серий.
  </p>

  <section v-else class="card card-body gap-3">
    <label>
      Серия
      <select
        class="form-select mt-1"
        :value="selectedId"
        :disabled="busy || !!editing"
        @change="selectSeries"
      >
        <option v-for="item in completedSeries" :key="item.id" :value="item.id">
          Серия {{ item.number }}
        </option>
      </select>
    </label>

    <template v-if="!shotsLoaded">
      <p v-if="busy" class="mb-0" role="status">Загружаем попадания…</p>
      <button
        v-else
        class="btn btn-outline-secondary align-self-start"
        @click="run(() => readShots(selectedId))"
      >
        Повторить загрузку попаданий
      </button>
    </template>

    <p v-else-if="!shots.length" class="mb-0 text-body-secondary">
      В этой серии нет зарегистрированных попаданий.
    </p>

    <form v-else-if="editing" class="vstack gap-3" @submit.prevent="save">
      <h2 class="h5 mb-0">Попадание № {{ editing.shot_number }}</h2>

      <fieldset :disabled="busy" class="vstack gap-3">
        <div class="row g-2">
          <label class="col-12 col-sm-6">
            X, мм
            <input v-model="x" class="form-control mt-1" required />
          </label>
          <label class="col-12 col-sm-6">
            Y, мм
            <input v-model="y" class="form-control mt-1" required />
          </label>
        </div>

        <label class="form-check">
          <input v-model="included" type="checkbox" class="form-check-input" />
          <span class="form-check-label">Учитывать в результатах</span>
        </label>

        <label class="form-check">
          <input v-model="doubleHit" type="checkbox" class="form-check-input" />
          <span class="form-check-label">Двойное попадание</span>
        </label>

        <div class="d-flex flex-wrap gap-2">
          <button type="submit" class="btn btn-dark">Сохранить</button>
          <button
            type="button"
            class="btn btn-outline-secondary"
            @click="editing = null; error = ''"
          >
            Отмена
          </button>
        </div>
      </fieldset>
    </form>

    <div v-else class="table-responsive">
      <table class="table table-sm align-middle mb-0">
        <caption class="visually-hidden">Попадания выбранной серии</caption>
        <thead>
          <tr>
            <th scope="col">№</th>
            <th scope="col">X, мм</th>
            <th scope="col">Y, мм</th>
            <th scope="col">Состояние</th>
            <th scope="col"><span class="visually-hidden">Действия</span></th>
          </tr>
        </thead>
        <tbody>
          <tr v-for="shot in shots" :key="shot.id">
            <th scope="row">{{ shot.shot_number }}</th>
            <td>{{ shot.x_mm }}</td>
            <td>{{ shot.y_mm }}</td>
            <td>
              {{ shot.status === 'active' ? 'Учтено' : 'Исключено' }}
              <span v-if="shot.is_double_hit"> · двойное</span>
            </td>
            <td class="text-end">
              <button
                type="button"
                class="btn btn-sm btn-outline-secondary"
                :aria-label="`Изменить попадание № ${shot.shot_number}`"
                @click="edit(shot)"
              >
                Изменить
              </button>
            </td>
          </tr>
        </tbody>
      </table>
    </div>
  </section>
</template>