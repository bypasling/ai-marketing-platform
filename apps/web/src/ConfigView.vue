<script setup lang="ts">
import { computed, ref } from 'vue'
import {
  ChevronDown,
  CirclePause,
  RefreshCw,
  Layers3,
  Search,
  X,
  ListFilter,
  History,
  Undo2,
  ArrowRight,
  Check,
  Pause,
} from '@lucide/vue'
import { date, labelScope, levels, type Workspace, type FlagValue } from './api'
import { flags, groups, names, label, state } from './catalog'
import { useConfig } from './useConfig'
import Modal from './Modal.vue'
import ScopeForm from './ScopeForm.vue'

const props = defineProps<{ workspace: Workspace }>()
const emit = defineEmits<{ dirty: [dirty: boolean]; history: [] }>()
const {
  current,
  trial,
  busy,
  mode,
  scope,
  changes,
  reason,
  alert,
  notice,
  dialogError,
  conflict,
  pauseKey,
  toRelease,
  count,
  canWrite,
  canPause,
  canPauseHere,
  newValue,
  edit,
  reset,
  open,
  close,
  load,
  preview,
  pause,
  release,
  commit,
} = useConfig(props.workspace, (b) => emit('dirty', b))
const choices: FlagValue[] = [null, false, true]
const group = ref(groups[0].id),
  search = ref(''),
  filter = ref('all')
const term = computed(() => search.value.trim().toLowerCase())
const global = computed(() => !!term.value || filter.value !== 'all')
const selectedGroup = computed(() => groups.find((g) => g.id === group.value)!)
const matching = computed(() =>
  flags.filter((f) => {
    const row = current.value?.flags[f.key]
    if (!row) return false
    if (term.value && !(f.key + ' ' + f.label + ' ' + f.detail).toLowerCase().includes(term.value))
      return false
    if (filter.value === 'draft') return f.key in changes.value
    return filter.value === 'all' || row.state === filter.value
  }),
)
const visible = computed(() =>
  global.value ? matching.value : matching.value.filter((f) => f.group === group.value),
)
const info = computed(() => {
  const rows = Object.values(current.value?.flags || {})
  return {
    on: rows.filter((f) => f.enabled).length,
    blocked: rows.filter((f) => f.state === 'waiting').length,
    paused: rows.filter((f) => f.state === 'paused').length,
  }
})
const affected = computed(() => [
  ...new Set([...Object.keys(changes.value), ...(trial.value?.affected || [])]),
])
const filters = computed(() => [
  { key: 'all', title: '全部状态' },
  { key: 'enabled', title: '已开启 · ' + info.value.on },
  { key: 'waiting', title: '待依赖 · ' + info.value.blocked },
  { key: 'paused', title: '已暂停 · ' + info.value.paused },
  { key: 'draft', title: '已修改 · ' + count.value },
])
const commandTitle = computed(
  () =>
    ({
      preview: '预览变更',
      pause: '暂停功能',
      release: '解除暂停',
      pauses: '暂停清单',
      scope: '',
      '': '',
    })[mode.value],
)
function select(id: string) {
  group.value = id
  search.value = ''
  filter.value = 'all'
}
function chooseScope() {
  if (count.value && !window.confirm('切换范围会放弃未保存的修改，继续吗？')) return
  open('scope')
}
function resetDraft() {
  if (count.value && !window.confirm('放弃所有未保存的修改？')) return
  reset()
  if (filter.value === 'draft') filter.value = 'all'
}
function dependency(key: string) {
  search.value = key
  filter.value = 'all'
}
</script>
<template>
  <div class="page-heading">
    <div>
      <h1>功能开关</h1>
      <p>
        共 {{ groups.length }} 个模块，{{ flags.length }}
        项配置。开关只管理功能设置，实际执行仍需对应授权。
      </p>
    </div>
    <div class="tools" v-if="current">
      <button class="scope-button" :disabled="busy" @click="chooseScope">
        <Layers3 />
        <span>{{ labelScope(current.scope) }}</span>
        <ChevronDown />
      </button>
      <button v-if="canPause" :disabled="busy" @click="open('pauses')">
        <CirclePause />
        暂停清单
        <span v-if="current.pauses.length">{{ current.pauses.length }}</span>
      </button>
      <button class="primary" :disabled="busy || !count || conflict" @click="preview()">
        <Check />
        预览变更{{ count ? ' (' + count + ')' : '' }}
      </button>
    </div>
  </div>
  <div v-if="alert" class="error message" role="alert">
    <span>{{ alert }}</span>
    <button v-if="conflict" @click="preview(true)" :disabled="busy">重新核对</button>
    <button v-else-if="!current" @click="load()">重试</button>
    <button v-else aria-label="关闭提醒" class="icon" @click="alert = ''"><X /></button>
  </div>
  <div v-if="notice" class="notice message" role="status">
    <span>{{ notice }}</span>
    <button
      v-if="workspace.permissions.includes('audit.read')"
      class="text-btn"
      @click="emit('history')"
    >
      <History />
      查看记录
    </button>
    <button class="icon" aria-label="关闭通知" @click="notice = ''"><X /></button>
  </div>
  <div v-if="!current && busy" class="skeleton" role="status" aria-label="正在加载开关">
    <div v-for="i in 6" :key="i" />
  </div>
  <template v-if="current">
    <div v-if="current.scope !== 'workspace'" class="scope-note">
      当前范围为 {{ labelScope(current.scope) }}。
      <span v-for="(val, k) in scope.parents" :key="k">{{ levels[k] }} {{ val }} ·</span>
      {{
        scope.expires
          ? '到期 ' + scope.expires.replace('T', ' ') + '（北京时间）'
          : '未设置的开关继承上级配置。'
      }}
    </div>
    <div class="settings-grid" :class="{ 'with-drafts': !!count }">
      <aside class="modules" aria-label="功能模块">
        <h2>
          功能模块
          <span>{{ groups.length }}</span>
        </h2>
        <select
          aria-label="选择功能模块"
          :value="global ? '' : group"
          @change="select(($event.target as HTMLSelectElement).value)"
        >
          <option v-if="global" value="" disabled>全部模块</option>
          <option v-for="g in groups" :key="g.id" :value="g.id">
            {{ g.title }} ({{ g.flags.length }})
          </option>
        </select>
        <div class="module-list">
          <button
            v-for="g in groups"
            :key="g.id"
            :aria-pressed="!global && group === g.id"
            @click="select(g.id)"
          >
            <span>{{ g.title }}</span>
            <span>{{ g.flags.length }}</span>
          </button>
        </div>
      </aside>
      <section class="paper feature-table">
        <div class="table-tools">
          <div class="field-icon search">
            <Search />
            <input
              type="search"
              v-model="search"
              aria-label="搜索全部功能"
              placeholder="搜索全部功能或开关键"
            />
            <button v-if="search" class="icon" aria-label="清空搜索" @click="search = ''"><X /></button>
          </div>
          <select v-model="filter" aria-label="按开关状态筛选">
            <option v-for="f in filters" :key="f.key" :value="f.key">{{ f.title }}</option>
          </select>
          <button
            class="icon"
            aria-label="刷新配置"
            title="刷新配置"
            :disabled="busy || !!count"
            @click="load()"
          >
            <RefreshCw />
          </button>
        </div>
        <div class="module-header">
          <div>
            <h2>
              {{ global ? '全部模块' : selectedGroup.title }}
              <span class="small">{{ visible.length }} 项</span>
            </h2>
            <p>{{ global ? '正在所有模块中筛选。' : selectedGroup.desc }}</p>
          </div>
          <button v-if="global" class="text-btn" @click="select(group)">返回模块</button>
          <span v-else class="version" title="当前工作区配置版本">v{{ current.version }}</span>
        </div>
        <div class="table-head" aria-hidden="true">
          <span>功能与用途</span>
          <span>当前生效状态</span>
          <span>{{ levels[scope.kind] }}设置</span>
          <span></span>
        </div>
        <div v-if="!visible.length" class="empty">
          <ListFilter />
          <h3>没有符合条件的开关</h3>
          <button class="text-btn" @click="select(group)">清除搜索与筛选</button>
        </div>
        <article
          v-for="item in visible"
          :key="item.key"
          class="switch-row"
          :data-testid="'flag-' + item.key"
          :class="{ edited: item.key in changes }"
        >
          <div class="flag-desc">
            <h3 :title="item.key">
              {{ item.label }}
              <span v-if="item.key in changes" class="draft">待保存</span>
            </h3>
            <p>{{ item.detail }}</p>
            <div v-if="current.flags[item.key].missing_dependencies.length" class="requires">
              需先开启
              <button
                v-for="key in current.flags[item.key].missing_dependencies"
                :key
                type="button"
                @click="dependency(key)"
              >
                {{ names[key] }}
              </button>
            </div>
            <small v-if="current.flags[item.key].expires_at">
              生效至 {{ date(current.flags[item.key].expires_at!) }}（北京时间）
            </small>
          </div>
          <div class="effective">
            <span :class="'signal ' + current.flags[item.key].state">
              {{ state(current.flags[item.key]) }}
            </span>
            <small
              v-if="
                current.flags[item.key].source_scope &&
                current.flags[item.key].source_scope !== scope.kind
              "
            >
              来自{{ levels[current.flags[item.key].source_scope!] }}
            </small>
          </div>
          <div class="segment" role="group" :aria-label="item.label + '设置'">
            <button
              v-for="choice in choices"
              :key="String(choice)"
              :aria-pressed="newValue(item.key) === choice"
              :class="choice === true ? 'on' : choice === false ? 'off' : ''"
              :disabled="busy || !canWrite"
              @click="edit(item.key, choice)"
            >
              {{ label(choice) }}
            </button>
          </div>
          <button
            v-if="canPauseHere"
            class="icon pause-one"
            :disabled="busy || current.flags[item.key].state === 'paused'"
            :aria-label="'暂停' + item.label"
            :title="'暂停' + item.label"
            @click="pause(item.key)"
          >
            <Pause />
          </button>
        </article>
      </section>
    </div>
    <div v-if="count" class="save-bar">
      <span>{{ count }} 项待保存</span>
      <button @click="resetDraft" :disabled="busy">
        <Undo2 />
        放弃修改
      </button>
      <button class="primary" @click="conflict ? preview(true) : preview()" :disabled="busy">
        {{ conflict ? '核对修改' : '预览变更' }}
        <ArrowRight />
      </button>
    </div>
    <ScopeForm
      v-if="mode === 'scope'"
      :selection="scope"
      :busy
      :error="dialogError"
      @apply="load"
      @close="close"
    />
    <Modal v-else-if="mode" :title="commandTitle" :busy @close="close">
      <template v-if="mode === 'pauses'">
        <p>暂停优先于开关设置。解除后会按当前配置重新判断。</p>
        <div v-if="!current.pauses.length" class="empty">当前工作区没有暂停项。</div>
        <div v-for="entry in current.pauses" :key="entry.id" class="pause-item">
          <div>
            <b>{{ names[entry.key] || '全部功能' }} · {{ labelScope(entry.scope) }}</b>
            <p>{{ entry.reason }}</p>
            <small>{{ entry.actor }} · {{ date(entry.created_at) }}</small>
          </div>
          <button @click="release(entry)">解除暂停</button>
        </div>
        <footer>
          <button v-if="canPauseHere" class="danger" @click="pause('*')">暂停当前范围全部功能</button>
          <button @click="close">完成</button>
        </footer>
      </template>
      <form v-else @submit.prevent="commit">
        <template v-if="mode === 'preview' && trial">
          <p>
            {{ labelScope(current.scope) }} · 基于 v{{ current.version }}，修改
            {{ count }} 项，以下包含受影响的依赖。
          </p>
          <div class="diff-list preview">
            <div v-for="key in affected" :key>
              <div>
                <strong>{{ names[key] }}</strong>
                <small>{{ state(current.flags[key]) }} → {{ state(trial.flags[key]) }}</small>
              </div>
              <span v-if="key in changes">
                {{ label(current.flags[key].value) }} → {{ label(changes[key]) }}
              </span>
              <span v-else>依赖变化</span>
            </div>
          </div>
        </template>
        <p v-else-if="mode === 'pause'">
          将暂停{{ labelScope(current.scope) }}的「{{
            names[pauseKey] || '全部功能'
          }}」。原有开关设置会保留。
        </p>
        <p v-else-if="toRelease">
          解除{{ labelScope(toRelease.scope) }}的「{{
            names[toRelease.key] || '全部功能'
          }}」暂停后，按已保存的设置生效。
        </p>
        <label>
          {{ mode === 'preview' ? '变更原因' : mode === 'pause' ? '暂停原因' : '解除原因' }}
          <input
            v-model="reason"
            maxlength="300"
            required
            placeholder="简述原因，便于日后核对"
            autofocus
          />
        </label>
        <p v-if="dialogError" class="error" role="alert">{{ dialogError }}</p>
        <footer>
          <button type="button" :disabled="busy" @click="close">取消</button>
          <button :class="mode === 'pause' ? 'danger' : 'primary'" :disabled="busy || !reason.trim()">
            {{
              busy
                ? '正在保存…'
                : mode === 'preview'
                  ? '保存变更'
                  : mode === 'pause'
                    ? '确认暂停'
                    : '确认解除'
            }}
          </button>
        </footer>
      </form>
    </Modal>
  </template>
</template>
