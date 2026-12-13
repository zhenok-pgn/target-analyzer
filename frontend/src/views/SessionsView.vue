<script setup lang="ts">
import { computed, onMounted, ref } from 'vue'
import { RouterLink, useRoute, useRouter } from 'vue-router'

import { api, statusName, type Profile, type Session } from '../api.ts'
import SessionReview from '../components/SessionReview.vue'
import { useTask } from '../useTask.ts'

const router = useRouter()
const route = useRoute()

const reviewId = computed(() =>
  typeof route.query.review === 'string' ? route.query.review : '',
)

const sessions = ref<Session[]>([])
const profiles = ref<Profile[]>([])
const name = ref('')
const versionId = ref('')
const loaded = ref(false)
const { busy, error, run } = useTask()

function load() {
  void run(async () => {
    const [sessionList, profileList] = await Promise.all([
      api<Session[]>('/sessions'),
      api<Profile[]>('/profiles'),
    ])

    sessions.value = sessionList
    profiles.value = profileList.filter(profile => profile.versions.length > 0)
    loaded.value = true
  })
}

function create() {
  void run(async () => {
    const session = await api<Session>('/sessions', {
      method: 'POST',
      body: {
        name: name.value,
        profile_version_id: versionId.value,
        source_type: 'browser',
      },
    })

    await router.push({ name: 'workspace', params: { id: session.id } })
  })
}

onMounted(load)
</script>

<template>
  <SessionReview v-if="reviewId" :key="reviewId" :session-id="reviewId" />

  <template v-else>
    <h1 class="h3 mb-3">Сессии</h1>
    <p v-if="error" class="alert alert-secondary" role="alert">{{ error }}</p>

    <template v-if="!loaded">
      <p v-if="busy" role="status">Загружаем сессии…</p>
      <button v-else class="btn btn-outline-secondary" @click="load">
        Повторить
      </button>
    </template>

    <div v-else class="row g-3">
      <section class="col-12 col-lg-7">
        <div class="card card-body">
          <h2 class="h5">Мои сессии</h2>

          <p v-if="!sessions.length" class="text-body-secondary mb-0">
            Пока нет сессий.
          </p>

          <ul v-else class="list-group list-group-flush">
            <li
              v-for="item in sessions"
              :key="item.id"
              class="list-group-item px-0 d-flex flex-wrap align-items-center justify-content-between gap-2"
            >
              <div>
                <RouterLink
                  :to="{ name: 'workspace', params: { id: item.id } }"
                  class="link-dark fw-semibold text-break"
                >
                  {{ item.name }}
                </RouterLink>
                <div class="small text-body-secondary">
                  {{ new Date(item.created_at).toLocaleDateString('ru-RU') }}
                  · {{ statusName(item.status) }}
                </div>
              </div>

              <RouterLink
                v-if="item.status === 'completed'"
                :to="{ name: 'sessions', query: { review: item.id } }"
                class="btn btn-sm btn-outline-secondary"
              >
                Редактировать
              </RouterLink>
            </li>
          </ul>
        </div>
      </section>

      <section class="col-12 col-lg-5">
        <div class="card card-body">
          <h2 class="h5">Новая сессия</h2>

          <template v-if="!profiles.length">
            <p>Для новой сессии нужен профиль листа.</p>
            <RouterLink to="/profiles" class="btn btn-dark align-self-start">
              Создать профиль
            </RouterLink>
          </template>

          <form v-else class="vstack gap-3" @submit.prevent="create">
            <label>
              Название
              <input
                v-model.trim="name"
                class="form-control mt-1"
                required
                maxlength="200"
              />
            </label>

            <label>
              Профиль и версия
              <select v-model="versionId" class="form-select mt-1" required>
                <option value="" disabled>Выберите профиль</option>
                <optgroup
                  v-for="profile in profiles"
                  :key="profile.id"
                  :label="profile.name"
                >
                  <option
                    v-for="version in profile.versions"
                    :key="version.id"
                    :value="version.id"
                  >
                    {{ profile.name }} · версия {{ version.version }}
                  </option>
                </optgroup>
              </select>
            </label>

            <button type="submit" class="btn btn-dark align-self-start" :disabled="busy">
              Создать сессию
            </button>
          </form>
        </div>
      </section>
    </div>
  </template>
</template>