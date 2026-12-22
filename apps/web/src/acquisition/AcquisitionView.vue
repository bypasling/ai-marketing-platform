<script setup lang="ts">
import { computed, ref, onMounted, shallowRef } from 'vue'
import { ArrowRight, PackagePlus, RefreshCw, Import, SlidersHorizontal, X } from '@lucide/vue'
import { api, explain, type Workspace, type Config } from '../api'
import { names, state } from '../catalog'
import Modal from '../Modal.vue'
import { client, type Product, type Capabilities } from './data'
import ProductEditor from './ProductEditor.vue'
import ProductList from './ProductList.vue'
import LeadInbox from './LeadInbox.vue'
import LeadDetail from './LeadDetail.vue'
import IntakePanel from './IntakePanel.vue'
import SalesPanel from './SalesPanel.vue'
import FunnelReport from './FunnelReport.vue'
import ModelList from './ModelList.vue'

const props = defineProps<{ workspace: Workspace }>()
const emit = defineEmits<{ dirty: [boolean]; switches: [] }>()
const areas = {
  inbox: '线索池',
  products: '产品与画像',
  intake: '数据接入',
  sales: '客户与销售',
  report: '来源分析',
  models: '模型中心',
}
type Area = keyof typeof areas
const area = ref<Area>('inbox')
const service = client(props.workspace.id)
const products = shallowRef<Product[]>([]),
  caps = shallowRef<Capabilities>()
const busy = ref(false),
  error = ref(''),
  notice = ref(''),
  draft = ref(false)
const editor = ref(false),
  selected = shallowRef<Product>(),
  lead = ref(''),
  focusProduct = ref('')
const preview = shallowRef<Config>(),
  formError = ref(''),
  refresh = ref(0)
const missing = computed(() => caps.value?.preset.filter((k) => !caps.value?.enabled[k]) || [])
const enabled = computed(() => caps.value?.enabled || {})
const canCreate = computed(() => enabled.value['kb.products'])
const commerce = computed(() => enabled.value['crm.deal'] && enabled.value['crm.account'])
const decisions = computed(() => ({
  scope: { kind: 'workspace' },
  changes: Object.fromEntries(missing.value.map((k) => [k, true])),
  reason: '启用个人获客基础功能',
}))

function dirty(value: boolean) {
  draft.value = value
  emit('dirty', value)
}
function discard() {
  if (draft.value && !window.confirm('放弃尚未导入的内容？')) return false
  dirty(false)
  return true
}
function select(value: Area) {
  if (value === area.value || !discard()) return
  area.value = value
  notice.value = ''
}
async function load() {
  busy.value = true
  error.value = ''
  try {
    const [features, list] = await Promise.all([
      service.get<Capabilities>('/acquisition'),
      service.get<Product[]>('/products'),
    ])
    caps.value = features
    products.value = list
    if (!list.some((p) => p.id === focusProduct.value)) focusProduct.value = list[0]?.id || ''
    refresh.value++
  } catch (e) {
    error.value = explain(e)
  } finally {
    busy.value = false
  }
}
async function setup() {
  if (busy.value) return
  busy.value = true
  error.value = formError.value = ''
  try {
    const result = await service.preview<Config>('/features/preview', decisions.value)
    if (result.version !== caps.value?.version) {
      await load()
      error.value = '开关已更新。请重新预览当前配置。'
      return
    }
    preview.value = result
  } catch (e) {
    error.value = explain(e)
  } finally {
    busy.value = false
  }
}
async function enable() {
  if (!preview.value || busy.value) return
  busy.value = true
  formError.value = ''
  try {
    await api('/features', {
      workspace: props.workspace.id,
      method: 'PATCH',
      body: decisions.value,
      version: preview.value.version,
    })
    preview.value = undefined
    await load()
    if (missing.value.length) notice.value = '部分功能仍处于暂停或等待状态。请在功能开关中核对。'
  } catch (e) {
    formError.value = explain(e)
  } finally {
    busy.value = false
  }
}
function edit(product?: Product) {
  selected.value = product
  editor.value = true
}
async function saved(p: { id: string; version: number }) {
  editor.value = false
  focusProduct.value = p.id
  area.value = 'products'
  notice.value =
    '已保存产品版本 v' + p.version + (p.version > 1 ? '。已有线索保留原评分依据，需重新分析。' : '。')
  await load()
}
function openIntake(pid: string) {
  focusProduct.value = pid
  select('intake')
}
function changed(message: string) {
  refresh.value++
  notice.value = message
}
onMounted(load)
</script>

<template>
  <div class="acq">
    <div class="page-heading">
      <div>
        <h1>获客工作台</h1>
        <p v-if="area === 'inbox'">先看高意向需求，再按约定时间跟进。所有时间均为北京时间。</p>
      </div>
      <div class="tools">
        <button aria-label="刷新工作台" title="刷新工作台" :disabled="busy || draft" @click="load">
          <RefreshCw />
          刷新
        </button>
        <button
          v-if="area !== 'intake' && canCreate && (area === 'products' || !products.length)"
          :class="{ primary: !products.length }"
          @click="edit()"
        >
          <PackagePlus />
          新建产品
        </button>
        <button v-if="area !== 'intake' && products.length" class="primary" @click="select('intake')">
          <Import />
          导入需求
        </button>
      </div>
    </div>
    <div class="acq-nav" role="group" aria-label="获客功能">
      <button
        v-for="(name, key) in areas"
        :key="key"
        :aria-current="area === key ? 'page' : undefined"
        @click="select(key)"
      >
        {{ name }}
      </button>
    </div>
    <div v-if="error" class="error" role="alert">
      {{ error }}
      <button @click="load">重试</button>
    </div>
    <div v-if="notice" class="notice message">
      <span>{{ notice }}</span>
      <button class="icon" aria-label="关闭提示" @click="notice = ''"><X /></button>
    </div>
    <div v-if="!caps && busy" class="loading" role="status">正在读取工作台…</div>
    <template v-if="caps">
      <section
        v-if="missing.length && area === 'inbox' && !canCreate && !products.length"
        class="paper acq-start"
      >
        <div class="acq-intro">
          <h2>从第一条采购需求开始</h2>
          <p>
            先选择本工作区要启用的功能。可以用虚构的自动贴标机和 10
            条采购询价试跑，也可以直接录入自己的产品。
          </p>
          <button class="primary" :disabled="busy" @click="setup">
            预览获客开关
            <ArrowRight />
          </button>
          <button class="text-btn" @click="emit('switches')">逐项设置</button>
        </div>
        <ol class="acq-steps">
          <li>
            <b>定义产品与客户画像</b>
            <p>填写产品能做什么、适用行业和采购量。</p>
          </li>
          <li>
            <b>导入需求，先核对结果</b>
            <p>选择表格、单条原文或虚构的设备样本。</p>
          </li>
          <li>
            <b>确认高意向线索</b>
            <p>查看评分与原文，安排客户跟进。</p>
          </li>
        </ol>
      </section>
      <template v-else>
        <div v-if="missing.length" class="acq-line acq-alert">
          <span>{{ missing.length }} 项基础功能未生效，可在功能开关中查看。</span>
          <div class="acq-actions">
            <button v-if="area !== 'intake'" class="text-btn" @click="setup" :disabled="busy">
              预览获客开关
            </button>
            <button class="text-btn" @click="emit('switches')">
              <SlidersHorizontal />
              管理开关
            </button>
          </div>
        </div>
        <section
          v-if="!products.length && ['inbox', 'products', 'intake'].includes(area)"
          class="paper acq-pad"
        >
          <h2>先添加一个产品</h2>
          <p class="muted">为产品填写关键词、事实依据和客户条件，导入需求后就能看到匹配结果。</p>
          <div class="acq-actions">
            <button v-if="!canCreate" @click="emit('switches')">开启产品目录</button>
            <button v-else-if="area === 'intake'" class="primary" @click="edit()">新建产品</button>
            <button v-else class="text-btn" @click="edit()">
              填写产品资料
              <ArrowRight />
            </button>
          </div>
        </section>
        <LeadInbox
          v-else-if="area === 'inbox'"
          :workspace="workspace.id"
          :products
          :refresh
          :commerce
          @open="lead = $event"
          @intake="select('intake')"
          @sales="select('sales')"
        />
        <ProductList
          v-else-if="area === 'products'"
          :workspace="workspace.id"
          :products
          :can-create
          @edit="edit"
          @intake="openIntake"
        />
        <IntakePanel
          v-else-if="area === 'intake'"
          :workspace="workspace.id"
          :products
          :caps
          :initial="focusProduct"
          @dirty="dirty"
          @open="lead = $event"
          @inbox="select('inbox')"
        />
        <SalesPanel
          v-else-if="area === 'sales'"
          :workspace="workspace.id"
          :products
          :refresh
          :commerce
          @open="lead = $event"
        />
        <FunnelReport
          v-else-if="area === 'report'"
          :workspace="workspace.id"
          :products
          :enabled="enabled['report.funnel']"
        />
        <ModelList
          v-else-if="area === 'models'"
          :key="refresh"
          :workspace="workspace.id"
          @switches="emit('switches')"
        />
      </template>
      <ProductEditor
        v-if="editor"
        :workspace="workspace.id"
        :product="selected"
        :enabled
        @close="editor = false"
        @saved="saved"
        @dirty="emit('dirty', $event)"
      />
      <LeadDetail
        v-if="lead"
        :workspace
        :id="lead"
        :enabled
        @close="lead = ''"
        @changed="changed"
        @dirty="emit('dirty', draft || $event)"
      />
    </template>
    <Modal
      v-if="preview"
      class="acq-dialog"
      title="启用获客基础功能"
      :busy
      @close="preview = undefined"
    >
      <p>
        以下开关将应用于「{{
          workspace.name
        }}」。已暂停的功能保持暂停。不会接入外部平台、调用云端服务或导入样本。
      </p>
      <ul class="acq-flags">
        <li v-for="key in missing" :key="key">
          <span>{{ names[key] }}</span>
          <small>{{ state(preview.flags[key]) }}</small>
        </li>
      </ul>
      <p class="error" v-if="formError" role="alert">{{ formError }}</p>
      <div class="acq-actions acq-end">
        <button :disabled="busy" @click="preview = undefined">取消</button>
        <button
          class="primary"
          :disabled="busy || !missing.some((k) => preview?.flags[k].enabled)"
          @click="enable"
        >
          确认启用
        </button>
      </div>
    </Modal>
  </div>
</template>
