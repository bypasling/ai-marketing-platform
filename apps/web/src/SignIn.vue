<script setup lang="ts">
import { ref } from 'vue'
import { Eye, EyeOff, ArrowRight, KeyRound, UserRound, LockKeyhole } from '@lucide/vue'
import { api, explain, type Person } from './api'
import mark from './mark.svg'
defineProps<{ notice: string }>()
const emit = defineEmits<{ signed: [person: Person] }>()
const username = ref(''),
  password = ref(''),
  error = ref('')
const visible = ref(false),
  saving = ref(false)
async function login() {
  if (saving.value) return
  saving.value = true
  error.value = ''
  try {
    const person = await api<Person>('/auth/login', {
      method: 'POST',
      body: {
        username: username.value.trim(),
        password: password.value,
      },
    })
    emit('signed', person)
  } catch (err) {
    error.value = explain(err)
  } finally {
    saving.value = false
    password.value = ''
  }
}
</script>
<template>
  <main class="signin">
    <section class="splash">
      <div class="wordmark">
        <img :src="mark" alt="" />
        AI 营销
      </div>
      <div class="splash-copy">
        <h1>智能营销与获客</h1>
        <p>一个账号，按工作区管理你的营销配置。</p>
      </div>
      <svg class="map" aria-hidden="true" viewBox="0 0 660 368" fill="none">
        <g stroke="currentColor" stroke-width="1.25">
          <path
            v-for="i in 18"
            :key="i"
            :d="
              'M -10 ' +
              (100 + i * 15) +
              ' C 160 ' +
              (100 + i * 15) +
              ' 145 ' +
              (260 - i * 7) +
              ' 300 ' +
              (260 - i * 7) +
              ' S 470 ' +
              (8 + i * 13) +
              ' 665 ' +
              (8 + i * 13)
            "
            :opacity="0.14 + i * 0.024"
          />
        </g>
        <path d="M-10 280C160 280 145 176 300 176S470 164 665 164" stroke="#a1f2cd" stroke-width="2" />
        <g fill="#b4f4be" stroke="#103e41" stroke-width="6">
          <circle cx="300" cy="176" r="10" />
          <circle cx="571" cy="165" r="8" />
          <circle cx="76" cy="268" r="8" />
        </g>
      </svg>
      <div class="splash-foot">
        <LockKeyhole />
        个人模式
      </div>
    </section>
    <section class="auth-area">
      <form class="login" @submit.prevent="login">
        <h2>登录控制台</h2>
        <p class="muted">使用本机初始化时设置的账号和密码。</p>
        <label for="login-user">账号</label>
        <div class="field-icon">
          <UserRound />
          <input
            id="login-user"
            v-model="username"
            autocomplete="username"
            required
            maxlength="96"
            placeholder="输入账号"
            autocapitalize="off"
            spellcheck="false"
          />
        </div>
        <label for="login-secret">密码</label>
        <div class="field-icon">
          <KeyRound />
          <input
            id="login-secret"
            v-model="password"
            :type="visible ? 'text' : 'password'"
            required
            maxlength="256"
            autocomplete="current-password"
            placeholder="输入密码"
          />
          <button
            type="button"
            class="icon"
            :aria-label="visible ? '隐藏密码' : '显示密码'"
            @click="visible = !visible"
          >
            <EyeOff v-if="visible" />
            <Eye v-else />
          </button>
        </div>
        <p v-if="error || notice" :class="error ? 'error' : 'notice'" role="alert">
          {{ error || notice }}
        </p>
        <button class="primary login-btn" :disabled="saving">
          {{ saving ? '正在登录…' : '登录' }}
          <ArrowRight />
        </button>
      </form>
    </section>
  </main>
</template>
