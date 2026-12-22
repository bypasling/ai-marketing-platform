<script setup lang="ts">
import { onMounted, ref } from 'vue'
import { RotateCcw, RefreshCw, ListFilter } from '@lucide/vue'
import { api, explain, date, labelScope, type Workspace, type Config, type Audit } from './api'
import { label, names } from './catalog'
import Modal from './Modal.vue'

const props = defineProps<{ workspace: Workspace }>()
const history = ref<Audit[]>([]),
  version = ref(0),
  more = ref(false)
const busy = ref(false),
  error = ref(''),
  message = ref(''),
  reason = ref('')
const restoring = ref<number | null>(null),
  formError = ref('')
const actions: Record<string, string> = {
  'workspace.created': '创建工作区',
  'workspace.renamed': '重命名工作区',
  'features.changed': '修改功能开关',
  'features.paused': '暂停功能',
  'features.resumed': '解除暂停',
  'features.restored': '还原开关配置',
  'member.added': '添加成员',
  'member.removed': '移除成员',
  'member.changed': '调整成员角色',
  'product.saved': '保存产品版本',
  'source.imported': '导入需求',
  'lead.reviewed': '人工复核线索',
  'lead.analyzed': '重新分析线索',
  'deal.opened': '创建销售机会',
  'deal.updated': '记录跟进',
  'model.queued': '提交模型复核',
}
function canRestore(v?: number) {
  return (
    v !== undefined && v < version.value && props.workspace.permissions.includes('features.restore')
  )
}
async function load(append = false) {
  error.value = ''
  busy.value = true
  try {
    const options = { workspace: props.workspace.id }
    const end = append ? history.value.at(-1)?.id : null
    if (!append) version.value = (await api<Config>('/features', options)).version
    const log = await api<Audit[]>('/audit?limit=30' + (end ? '&before=' + end : ''), options)
    more.value = log.length === 30
    history.value = append ? [...history.value, ...log] : log
  } catch (err) {
    error.value = explain(err)
  } finally {
    busy.value = false
  }
}
function ask(v: number) {
  restoring.value = v
  reason.value = ''
  formError.value = ''
}
async function restore() {
  if (restoring.value === null || busy.value || !reason.value.trim()) return
  busy.value = true
  formError.value = ''
  try {
    const res = await api<Config>('/features/versions/' + restoring.value + '/restore', {
      method: 'POST',
      workspace: props.workspace.id,
      version: version.value,
      body: { reason: reason.value.trim() },
    })
    message.value = '已还原为新版本 v' + res.version + '，暂停状态保持不变。'
    restoring.value = null
    await load()
  } catch (err) {
    formError.value = explain(err)
  } finally {
    busy.value = false
  }
}
onMounted(() => load())
</script>
<template>
  <div class="narrow">
    <div class="page-heading">
      <div>
        <h1>变更记录</h1>
        <p>{{ workspace.name }} · 北京时间 · 当前版本 v{{ version }}</p>
      </div>
      <div class="tools">
        <button v-if="version > 0 && canRestore(0)" :disabled="busy" @click="ask(0)">
          还原初始配置
        </button>
        <button :disabled="busy" @click="load()">
          <RefreshCw />
          刷新
        </button>
      </div>
    </div>
    <p v-if="error" role="alert" class="error">{{ error }}</p>
    <p v-if="message" role="status" class="notice">{{ message }}</p>
    <section class="paper history">
      <div v-if="busy && !history.length" class="loading">正在读取记录…</div>
      <div v-if="!busy && !history.length && !error" class="empty">
        <ListFilter />
        保存配置后可在这里查看变更。
      </div>
      <article v-for="row in history" :key="row.id">
        <div class="log-title">
          <span class="version" v-if="row.detail.version">v{{ row.detail.version }}</span>
          <h2>{{ actions[row.action] || row.action }}</h2>
          <span v-if="row.detail.changes?.scope" class="muted">
            {{ labelScope(row.detail.changes.scope) }}
          </span>
          <button
            v-if="canRestore(row.detail.version)"
            class="text-btn"
            :disabled="busy"
            @click="ask(row.detail.version!)"
          >
            <RotateCcw />
            还原此版本
          </button>
        </div>
        <p>{{ row.detail.reason || row.detail.name || row.detail.from + ' → ' + row.detail.to }}</p>
        <p v-if="row.detail.changes?.key">{{ names[row.detail.changes.key] || '全部功能' }}</p>
        <p v-if="row.detail.changes?.from_version !== undefined">
          使用 v{{ row.detail.changes.from_version }} 的配置
        </p>
        <div v-if="row.detail.changes?.items" class="diff-list">
          <div v-for="(item, key) in row.detail.changes.items" :key>
            <span>{{ names[key] || key }}</span>
            <span>{{ label(item.from?.value ?? null) }} → {{ label(item.to?.value ?? null) }}</span>
          </div>
        </div>
        <small>{{ row.username }} · {{ date(row.created_at) }}</small>
      </article>
    </section>
    <button v-if="more" class="more" :disabled="busy" @click="load(true)">更早记录</button>
    <Modal v-if="restoring !== null" title="还原工作区配置" :busy @close="restoring = null">
      <form @submit.prevent="restore">
        <p>使用 v{{ restoring }} 的全部作用域设置创建新版本。原有记录和紧急暂停会保留。</p>
        <label>
          还原原因
          <input v-model="reason" maxlength="300" required autofocus placeholder="请填写原因" />
        </label>
        <p v-if="formError" class="error" role="alert">{{ formError }}</p>
        <footer>
          <button type="button" :disabled="busy" @click="restoring = null">取消</button>
          <button class="primary" :disabled="busy || !reason.trim()">确认还原</button>
        </footer>
      </form>
    </Modal>
  </div>
</template>
