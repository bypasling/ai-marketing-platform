<script setup lang="ts">
import { ref } from 'vue'
import { KeyRound } from '@lucide/vue'
import { api, explain, type Person } from './api'
defineProps<{ person: Person }>()
const emit = defineEmits<{ loggedOut: [] }>()
const current = ref(''),
  next = ref(''),
  confirm = ref(''),
  error = ref(''),
  busy = ref(false)
async function change() {
  if (busy.value) return
  if (next.value !== confirm.value) {
    error.value = '两次输入的新密码不一致。'
    return
  }
  if (next.value.length < 12 || !next.value.trim()) {
    error.value = '请输入至少 12 个字符的新密码。'
    return
  }
  error.value = ''
  busy.value = true
  try {
    await api('/auth/password', {
      method: 'POST',
      body: { current_password: current.value, new_password: next.value },
    })
    emit('loggedOut')
  } catch (err) {
    error.value = explain(err)
  } finally {
    current.value = ''
    next.value = ''
    confirm.value = ''
    busy.value = false
  }
}
</script>
<template>
  <div class="narrow">
    <div class="page-heading">
      <div>
        <h1>账号安全</h1>
        <p>当前账号为 {{ person.username }}，修改密码后所有设备都需要重新登录。</p>
      </div>
    </div>
    <form class="paper password-form" @submit.prevent="change">
      <h2>修改密码</h2>
      <input
        class="visually-hidden"
        :value="person.username"
        autocomplete="username"
        tabindex="-1"
        readonly
        aria-label="账号"
      />
      <label>
        当前密码
        <input
          v-model="current"
          type="password"
          required
          maxlength="256"
          autocomplete="current-password"
        />
      </label>
      <label>
        新密码
        <input
          v-model="next"
          type="password"
          required
          minlength="12"
          maxlength="256"
          autocomplete="new-password"
          placeholder="至少 12 个字符"
        />
      </label>
      <label>
        确认新密码
        <input
          v-model="confirm"
          type="password"
          required
          minlength="12"
          maxlength="256"
          autocomplete="new-password"
        />
      </label>
      <p v-if="error" class="error" role="alert">{{ error }}</p>
      <button class="primary" :disabled="busy">
        <KeyRound />
        更新密码并退出
      </button>
    </form>
  </div>
</template>
