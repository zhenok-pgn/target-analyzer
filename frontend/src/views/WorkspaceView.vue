<script setup lang="ts">
import { computed, onMounted, ref } from 'vue'
import { RouterLink } from 'vue-router'

import { api, statusName, type Series, type Session } from '../api'
import CameraPanel from '../components/CameraPanel.vue'
import { useTask } from '../useTask'

const props = defineProps<{ id: string }>()
const session = ref<Session | null>(null)
const series = ref<Series[]>([])
const selectedId = ref('')
const { busy, error, run } = useTask()

const selected = computed(() => series.value.find(item => item.id === selectedId.value))
const editable = computed(() =>
  session.value?.status === 'created' || session.value?.status === 'processing',
)

function load() {
  void run(async () => {
    const [item, list] = await Promise.all([
      api<Session>(`/sessions/${props.id}`),
      api<Series[]>(`/sessions/${props.id}/series`),
    ])
    session.value = item
    series.value = list
    selectedId.value = list.find(entry => entry.status === 'active')?.id ?? list[0]?.id ?? ''
  })
}

function createSeries() {
  void run(async () => {
    const item = await api<Series>(`/sessions/${props.id}/series`, {
      method: 'POST',
      body: {},
    })
    series.value.push(item)
    selectedId.value = item.id
  })
}

onMounted(load)
</script>

<template>
  <RouterLink to="/sessions" class="link-secondary">К списку сессий</RouterLink>

  <p v-if="error" class="alert alert-secondary mt-3" role="alert">{{ error }}</p>
  <template v-if="!session">
    <p v-if="busy" class="mt-3" role="status">Открываем сессию…</p>
    <button v-else class="btn btn-outline-secondary d-block mt-3" @click="load">
      Повторить
    </button>
  </template>

  <template v-else>
    <div class="my-3">
      <h1 class="h3 mb-1 text-break">{{ session.name }}</h1>
      <p class="text-body-secondary mb-0">Сессия · {{ statusName(session.status) }}</p>
    </div>

    <div class="row g-3">
      <div class="col-12 col-lg-8">
        <CameraPanel v-if="session.source_type === 'browser' && editable"
          :session-id="session.id" />
        <section v-else class="card card-body">
          <h2 class="h5">Источник</h2>
          <p class="mb-0">
            {{ session.source_type === 'browser'
              ? 'Сессия закрыта. Передача с камеры завершена.'
              : 'Для этой сессии выбран другой источник.' }}
          </p>
        </section>
      </div>

      <div class="col-12 col-lg-4">
        <section class="card card-body gap-3">
          <h2 class="h5 mb-0">Серии</h2>
          <p v-if="!series.length" class="text-body-secondary mb-0">
            В этой сессии пока нет серий.
          </p>

          <template v-else>
            <label>Текущая серия
              <select v-model="selectedId" class="form-select mt-1">
                <option v-for="item in series" :key="item.id" :value="item.id">
                  Серия {{ item.number }}
                </option>
              </select>
            </label>
            <p v-if="selected" class="small text-body-secondary mb-0">
              Состояние: {{ statusName(selected.status) }}
            </p>
          </template>

          <button v-if="editable" class="btn btn-outline-secondary align-self-start"
            :disabled="busy" @click="createSeries">
            Добавить серию
          </button>
        </section>
      </div>
    </div>
  </template>
</template>