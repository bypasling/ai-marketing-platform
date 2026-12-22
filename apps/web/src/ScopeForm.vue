<script setup lang="ts">
import { computed, ref } from 'vue'
import { levels } from './api'
import { type Selection } from './useConfig'
import Modal from './Modal.vue'
const props = defineProps<{ selection: Selection; busy: boolean; error: string }>()
const emit = defineEmits<{ apply: [selection: Selection]; close: [] }>()
const available = Object.keys(levels).slice(1)
const kind = ref(props.selection.kind)
const ids = ref<Record<string, string>>({ ...props.selection.parents })
if (props.selection.id) ids.value[kind.value] = props.selection.id
const parents = computed(() => available.slice(1, available.indexOf(kind.value)))
const expires = ref(props.selection.expires || '')
const invalidTime = computed(
  () =>
    kind.value === 'run' && !!expires.value && Date.parse(expires.value + ':00+08:00') <= Date.now(),
)
const pattern = '[a-zA-Z0-9_.:\\-]{1,96}'
function apply() {
  if (invalidTime.value) return
  const clean = Object.fromEntries(
    parents.value.filter((k) => ids.value[k]).map((k) => [k, ids.value[k]]),
  )
  emit('apply', {
    kind: kind.value,
    id: kind.value === 'workspace' ? undefined : ids.value[kind.value],
    parents: clean,
    expires: kind.value === 'run' ? expires.value : undefined,
  })
}
</script>
<template>
  <Modal title="选择配置范围" :busy @close="emit('close')">
    <form @submit.prevent="apply">
      <label>
        配置层级
        <select v-model="kind">
          <option v-for="key in available" :value="key" :key>{{ levels[key] }}</option>
        </select>
      </label>
      <template v-if="kind !== 'workspace'">
        <label>
          {{ levels[kind] }}标识
          <input
            v-model.trim="ids[kind]"
            required
            :pattern
            maxlength="96"
            placeholder="例如，account-01"
          />
        </label>
        <p class="muted">同一层级的标识在工作区内唯一。使用英文、数字或 . _ : -</p>
        <label v-if="kind === 'run'">
          到期时间（北京时间）
          <input type="datetime-local" v-model="expires" required />
        </label>
        <p v-if="invalidTime" class="error" role="alert">请选择未来的时间。</p>
        <details v-if="parents.length">
          <summary>指定要继承的上级范围</summary>
          <p class="muted">留空时跳过相应层级。上级选择用于本次判定。</p>
          <label v-for="key in parents" :key>
            {{ levels[key] }}标识
            <input v-model.trim="ids[key]" :pattern maxlength="96" placeholder="可选" />
          </label>
        </details>
      </template>
      <p v-else class="muted">工作区设置适用于没有单独覆盖的品牌、渠道、账号和活动。</p>
      <p v-if="error" class="error" role="alert">{{ error }}</p>
      <footer>
        <button type="button" :disabled="busy" @click="emit('close')">取消</button>
        <button class="primary" :disabled="busy || invalidTime">应用范围</button>
      </footer>
    </form>
  </Modal>
</template>
