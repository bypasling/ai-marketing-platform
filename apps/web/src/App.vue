<script setup lang="ts">
import { ref, computed, onMounted, onBeforeUnmount } from 'vue'
import {
  SlidersHorizontal,
  Layers3,
  History,
  CircleUserRound,
  LogOut,
  ChevronsUpDown,
} from '@lucide/vue'
import { api, ApiError, explain, type Person, type Workspace } from './api'
import mark from './mark.svg'
import SignIn from './SignIn.vue'
import ConfigView from './ConfigView.vue'
import HistoryView from './HistoryView.vue'
import WorkspaceView from './WorkspaceView.vue'
import AccountView from './AccountView.vue'

const person = ref<Person | null>(null)
const spaces = ref<Workspace[]>([])
const selected = ref(''),
  notice = ref(''),
  error = ref('')
const starting = ref(true),
  loading = ref(false),
  dirty = ref(false)
const workspace = computed(() => spaces.value.find((w) => w.id === selected.value))
const tabs = [
  { id: 'switches', title: '功能开关', icon: SlidersHorizontal },
  { id: 'history', title: '变更记录', icon: History },
  { id: 'spaces', title: '工作区管理', icon: Layers3 },
  { id: 'account', title: '账号安全', icon: CircleUserRound },
]
const tab = ref('switches')
const canViewHistory = computed(() => workspace.value?.permissions.includes('audit.read'))
const visibleTabs = computed(() => tabs.filter((t) => t.id !== 'history' || canViewHistory.value))
const remember = (user: string) => 'console.workspace.' + user

function discard() {
  if (dirty.value && !window.confirm('仍有未保存的开关修改。放弃这些修改并离开？')) return false
  dirty.value = false
  return true
}
function choose(id: string) {
  selected.value = id
  if (person.value) sessionStorage.setItem(remember(person.value.id), id)
  if (tab.value === 'history' && !canViewHistory.value) tab.value = 'switches'
}
function changeSpace(event: Event) {
  const el = event.target as HTMLSelectElement
  if (!discard()) {
    el.value = selected.value
    return
  }
  choose(el.value)
}
function changeTab(id: string) {
  if (id !== tab.value && discard()) tab.value = id
}
function clear(message: string) {
  person.value = null
  spaces.value = []
  selected.value = ''
  dirty.value = false
  tab.value = 'switches'
  error.value = ''
  notice.value = message
}
function expired() {
  clear('登录已失效，请重新登录。')
}
async function loadSpaces(preferred?: string) {
  const user = person.value
  if (!user) return
  error.value = ''
  loading.value = true
  try {
    const list = await api<Workspace[]>('/workspaces')
    if (person.value?.id !== user.id) return
    spaces.value = list
    const id = preferred || sessionStorage.getItem(remember(user.id))
    choose(list.find((w) => w.id === id)?.id || list[0]?.id || '')
    if (!list.length) tab.value = 'spaces'
  } catch (err) {
    if (person.value) error.value = explain(err)
  } finally {
    loading.value = false
  }
}
async function signed(user: Person) {
  person.value = user
  notice.value = ''
  await loadSpaces()
}
async function start() {
  starting.value = true
  try {
    await signed(await api<Person>('/auth/me'))
  } catch (err) {
    if (!(err instanceof ApiError && err.status === 401)) notice.value = explain(err)
  } finally {
    starting.value = false
  }
}
async function logout() {
  if (!discard()) return
  try {
    await api('/auth/logout', { method: 'POST' })
    clear('已安全退出。')
  } catch (err) {
    if (person.value) error.value = explain(err)
  }
}
function beforeUnload(event: BeforeUnloadEvent) {
  if (dirty.value) {
    event.preventDefault()
    event.returnValue = true
  }
}
onMounted(async () => {
  window.addEventListener('beforeunload', beforeUnload)
  await start()
  window.addEventListener('session-expired', expired)
})
onBeforeUnmount(() => {
  window.removeEventListener('beforeunload', beforeUnload)
  window.removeEventListener('session-expired', expired)
})
</script>
<template>
  <div v-if="starting" class="loading" role="status">正在检查登录状态…</div>
  <SignIn v-else-if="!person" :notice @signed="signed" />
  <div v-else class="shell">
    <header class="appbar">
      <div class="bar-inner">
        <div class="wordmark">
          <img :src="mark" alt="" />
          AI 营销
        </div>
        <div v-if="spaces.length" class="workspace-switch">
          <select aria-label="当前工作区" :value="selected" :disabled="loading" @change="changeSpace">
            <option v-for="w in spaces" :key="w.id" :value="w.id">{{ w.name }}</option>
          </select>
          <ChevronsUpDown />
        </div>
        <nav aria-label="控制台">
          <button
            v-for="t in visibleTabs"
            :key="t.id"
            :aria-current="tab === t.id ? 'page' : undefined"
            @click="changeTab(t.id)"
          >
            <component :is="t.icon" />
            {{ t.title }}
          </button>
        </nav>
        <div class="user-box">
          <span :title="person.username">{{ person.username }}</span>
          <button class="icon" aria-label="退出登录" title="退出登录" @click="logout">
            <LogOut />
          </button>
        </div>
      </div>
    </header>
    <main class="console">
      <div v-if="error" class="error" role="alert">
        {{ error }}
        <button @click="loadSpaces()">重新加载</button>
      </div>
      <div v-if="loading" class="loading" role="status">正在读取工作区…</div>
      <AccountView
        v-else-if="tab === 'account'"
        :person
        @logged-out="clear('密码已更新，请重新登录。')"
      />
      <WorkspaceView
        v-else-if="tab === 'spaces'"
        :key="selected"
        :workspace
        :person
        @updated="loadSpaces"
      />
      <HistoryView v-else-if="workspace && tab === 'history'" :key="workspace.id" :workspace />
      <ConfigView
        v-else-if="workspace"
        :key="workspace.id"
        :workspace
        @dirty="dirty = $event"
        @history="changeTab('history')"
      />
    </main>
  </div>
</template>
