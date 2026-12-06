<script setup lang="ts">
import { onMounted, watch } from 'vue'
import { RouterLink, RouterView, useRoute, useRouter } from 'vue-router'

import { currentUser, restoreUser, signOut, token } from './api'
import { useTask } from './useTask'

const route = useRoute()
const router = useRouter()
const { busy, error, run } = useTask()

onMounted(() => {
  if (token.value) void run(restoreUser)
})

watch(token, (value) => {
  if (!value && route.name !== 'login') {
    void router.replace({ name: 'login', query: { next: route.fullPath } })
  }
})
</script>

<template>
  <header class="bg-white border-bottom">
    <div class="container py-3 d-flex align-items-center flex-wrap gap-3">
      <RouterLink class="text-dark text-decoration-none fw-semibold fs-5" to="/">
        Target Analyzer
      </RouterLink>

      <template v-if="currentUser">
        <nav class="d-flex gap-3" aria-label="Основная навигация">
          <RouterLink to="/sessions" class="link-dark"
            :class="{ 'fw-semibold': route.name !== 'profiles' }">
            Сессии
          </RouterLink>
          <RouterLink to="/profiles" class="link-dark"
            active-class="fw-semibold">
            Профили
          </RouterLink>
        </nav>

        <div class="ms-sm-auto d-flex align-items-center gap-2">
          <span class="small text-body-secondary text-break">
            {{ currentUser.login }}
          </span>
          <button class="btn btn-sm btn-outline-secondary" @click="signOut">
            Выйти
          </button>
        </div>
      </template>
    </div>
  </header>

  <main class="container py-4">
    <template v-if="token && !currentUser">
      <p v-if="busy" role="status">Проверяем вход…</p>
      <div v-else-if="error" class="card card-body">
        <p role="alert">{{ error }}</p>
        <div class="d-flex gap-2">
          <button class="btn btn-dark" @click="run(restoreUser)">Повторить</button>
          <button class="btn btn-outline-secondary" @click="signOut">Выйти</button>
        </div>
      </div>
    </template>

    <RouterView v-else-if="currentUser || route.name === 'login'"
      :key="route.path" />
  </main>
</template>