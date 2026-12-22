<script setup lang="ts">
import { onMounted, ref } from 'vue'
import { Plus, PencilLine, Layers3, UserRound } from '@lucide/vue'
import { api, explain, roles, type Workspace, type Person, type Member } from './api'
import Modal from './Modal.vue'

const props = defineProps<{ workspace?: Workspace; person: Person }>()
const emit = defineEmits<{ updated: [id: string] }>()
const people = ref<Member[]>([]),
  loading = ref(true),
  busy = ref(false)
const error = ref(''),
  formError = ref(''),
  name = ref(''),
  mode = ref<'new' | 'rename' | ''>('')
let requestKey = ''
async function load() {
  if (!props.workspace) return
  loading.value = true
  error.value = ''
  try {
    people.value = await api<Member[]>('/members', { workspace: props.workspace.id })
  } catch (err) {
    error.value = explain(err)
  } finally {
    loading.value = false
  }
}
onMounted(load)
function open(which: 'new' | 'rename') {
  mode.value = which
  formError.value = ''
  name.value = which === 'new' ? '' : props.workspace?.name || ''
  requestKey = crypto.randomUUID()
}
async function submit() {
  if (!name.value.trim() || busy.value) return
  busy.value = true
  formError.value = ''
  const create = mode.value === 'new'
  try {
    const result = await api<{ id: string }>(create ? '/workspaces' : '/workspaces/current', {
      method: create ? 'POST' : 'PATCH',
      workspace: create ? undefined : props.workspace?.id,
      body: { name: name.value.trim() },
      key: create ? requestKey : undefined,
    })
    mode.value = ''
    emit('updated', result.id)
  } catch (err) {
    formError.value = explain(err)
  } finally {
    busy.value = false
  }
}
</script>
<template>
  <div class="narrow">
    <div class="page-heading">
      <div>
        <h1>工作区管理</h1>
        <p>每个工作区独立保存功能设置和变更记录。</p>
      </div>
      <button class="primary" @click="open('new')">
        <Plus />
        新建工作区
      </button>
    </div>
    <section v-if="workspace" class="paper">
      <div class="workspace-info">
        <div class="tile-icon"><Layers3 /></div>
        <div class="flex-1">
          <h2>{{ workspace.name }}</h2>
          <p class="muted">{{ person.personal_only ? '个人模式 · 仅限本人使用' : '成员模式' }}</p>
        </div>
        <button v-if="workspace.permissions.includes('workspace.rename')" @click="open('rename')">
          <PencilLine />
          重命名
        </button>
      </div>
      <div class="members">
        <h3>当前成员</h3>
        <p v-if="error" role="alert" class="error">
          {{ error }}
          <button @click="load">重试</button>
        </p>
        <div v-else-if="loading" class="loading" role="status">正在读取成员…</div>
        <div v-for="m in people" :key="m.id" class="member">
          <UserRound />
          <span>{{ m.username }}</span>
          <small v-if="m.id === person.id">本人</small>
          <span class="role">{{ roles[m.role] }}</span>
        </div>
      </div>
    </section>
    <p v-else class="notice">请创建工作区后再配置功能。</p>
    <Modal v-if="mode" :title="mode === 'new' ? '新建工作区' : '重命名工作区'" :busy @close="mode = ''">
      <form @submit.prevent="submit">
        <label>
          工作区名称
          <input v-model="name" maxlength="80" required autofocus placeholder="例如，品牌运营" />
        </label>
        <p v-if="mode === 'new'" class="muted">创建后将切换到新工作区，所有开关使用实例默认设置。</p>
        <p v-if="formError" class="error" role="alert">{{ formError }}</p>
        <footer>
          <button type="button" :disabled="busy" @click="mode = ''">取消</button>
          <button class="primary" :disabled="busy || !name.trim()">
            {{ mode === 'new' ? '创建并切换' : '保存名称' }}
          </button>
        </footer>
      </form>
    </Modal>
  </div>
</template>
