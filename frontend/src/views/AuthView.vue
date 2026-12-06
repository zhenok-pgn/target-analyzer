<script setup lang="ts">
import { ref } from 'vue'
import { useRoute, useRouter } from 'vue-router'

import { api, signIn } from '../api'
import { useTask } from '../useTask'

const route = useRoute()
const router = useRouter()
const register = ref(false)
const login = ref('')
const password = ref('')
const notice = ref('')
const { busy, error, run } = useTask()

function toggleMode() {
  register.value = !register.value
  password.value = ''
  error.value = ''
  notice.value = ''
}

function submit() {
  void run(async () => {
    if (register.value) {
      await api('/auth/register', {
        method: 'POST', bearer: '',
        body: { login: login.value, password: password.value },
      })
      register.value = false
      notice.value = 'Учётная запись создана.'
    }

    await signIn(login.value, password.value)
    password.value = ''

    const next = route.query.next
    const target = typeof next === 'string' ? router.resolve(next) : null
    const allowed = ['sessions', 'profiles', 'workspace']
    await router.replace(
      target && allowed.includes(String(target.name)) ? target.fullPath : '/sessions',
    )
  })
}
</script>

<template>
  <div class="row justify-content-center">
    <div class="col-12 col-sm-9 col-md-7 col-lg-5">
      <section class="card">
        <div class="card-body p-4">
          <h1 class="h3 mb-4">{{ register ? 'Регистрация' : 'Вход' }}</h1>

          <form class="vstack gap-3" @submit.prevent="submit">
            <div>
              <label for="login" class="form-label">Логин</label>
              <input id="login" v-model.trim="login" class="form-control"
                autocomplete="username" required minlength="3" maxlength="100"
                pattern="[A-Za-z0-9_.\-]+" aria-describedby="login-help" />
              <div id="login-help" class="form-text">
                Латинские буквы, цифры, точка, дефис или подчёркивание.
              </div>
            </div>

            <div>
              <label for="password" class="form-label">Пароль</label>
              <input id="password" v-model="password" type="password"
                class="form-control" required :minlength="register ? 8 : 1"
                maxlength="128"
                :autocomplete="register ? 'new-password' : 'current-password'" />
              <div v-if="register" class="form-text">От 8 до 128 символов.</div>
            </div>

            <p v-if="notice" class="mb-0" role="status">{{ notice }}</p>
            <p v-if="error" class="mb-0" role="alert">{{ error }}</p>
            <button class="btn btn-dark" :disabled="busy">
              {{ busy ? 'Подождите…' : register ? 'Создать учётную запись' : 'Войти' }}
            </button>
          </form>

          <button type="button" class="btn btn-link link-dark px-0 mt-2"
            :disabled="busy" @click="toggleMode">
            {{ register ? 'У меня уже есть аккаунт' : 'Зарегистрироваться' }}
          </button>
        </div>
      </section>
    </div>
  </div>
</template>