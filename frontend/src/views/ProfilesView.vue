<script setup lang="ts">
import { onMounted, ref } from 'vue'
import { api, type Profile } from '../api'
import { useTask } from '../useTask'

const profiles = ref<Profile[]>([])
const name = ref('')
const width = ref(210)
const height = ref(297)
const loaded = ref(false)
const { busy, error, run } = useTask()

function load() {
  void run(async () => {
    profiles.value = await api<Profile[]>('/profiles')
    loaded.value = true
  })
}

function create() {
  void run(async () => {
    const profile = await api<Profile>('/profiles', {
      method: 'POST',
      body: {
        name: name.value,
        version: {
          sheet_width_mm: width.value,
          sheet_height_mm: height.value,
          aim_x_mm: width.value / 2,
          aim_y_mm: height.value / 2,
        },
      },
    })
    profiles.value.push(profile)
    name.value = ''
  })
}

onMounted(load)
</script>

<template>
  <h1 class="h3 mb-3">Профили</h1>
  <p v-if="error" class="alert alert-secondary" role="alert">{{ error }}</p>
  <template v-if="!loaded">
    <p v-if="busy" role="status">Загружаем профили…</p>
    <button v-else class="btn btn-outline-secondary" @click="load">Повторить</button>
  </template>

  <div v-else class="row g-3">
    <div class="col-12 col-lg-7">
      <div class="card">
        <div class="card-body">
          <h2 class="h5">Доступные профили</h2>
          <p v-if="!profiles.length" class="text-body-secondary mb-0">
            Для создания первой сессии добавьте профиль листа.
          </p>
          <ul v-else class="list-group list-group-flush">
            <li v-for="profile in profiles" :key="profile.id"
              class="list-group-item px-0 text-break">
              {{ profile.name }}
              <span class="text-body-secondary small">· Версий: {{ profile.versions.length }}</span>
            </li>
          </ul>
        </div>
      </div>
    </div>

    <div class="col-12 col-lg-5">
      <form class="card card-body gap-3" @submit.prevent="create">
        <h2 class="h5 mb-0">Новый профиль</h2>
        <label class="form-label mb-0">Название
          <input v-model.trim="name" class="form-control mt-1" required maxlength="150" />
        </label>
        <div class="row g-2">
          <label class="col-6">Ширина, мм
            <input v-model.number="width" class="form-control mt-1" type="number"
              min="1" max="9999999" step="1" required />
          </label>
          <label class="col-6">Высота, мм
            <input v-model.number="height" class="form-control mt-1" type="number"
              min="1" max="9999999" step="1" required />
          </label>
        </div>
        <p class="form-text m-0">Исходная точка профиля — центр листа.</p>
        <button class="btn btn-dark align-self-start" :disabled="busy">Создать профиль</button>
      </form>
    </div>
  </div>
</template>