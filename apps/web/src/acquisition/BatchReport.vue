<script setup lang="ts">
import { rowStates, statuses, points, type Receipt } from './data'
defineProps<{ receipt: Receipt }>()
defineEmits<{ open: [string] }>()
</script>
<template>
  <div class="acq-summary">
    <template v-for="(label, state) in rowStates" :key="state">
      <span
        v-if="receipt.counts[state]"
        :class="['error', 'conflict'].includes(state) ? 'acq-warning' : ''"
      >
        {{ label }}
        <b>{{ receipt.counts[state] }}</b>
      </span>
    </template>
  </div>
  <ol class="acq-rows">
    <li v-for="row in receipt.rows" :key="row.row" class="acq-result">
      <span class="small">第 {{ row.row }} 行</span>
      <div>
        <b>{{ row.channel || '待修正' }} · {{ rowStates[row.state] }}</b>
        <p v-if="row.excerpt">{{ row.excerpt }}</p>
        <p :class="row.status === 'valid' ? 'muted' : 'acq-warning'">{{ row.reason }}</p>
      </div>
      <div class="acq-state">
        <b v-if="row.status">{{ statuses[row.status] }}</b>
        <span v-if="row.grade">{{ row.grade }} · {{ points(row.score) }}</span>
        <button class="text-btn" v-if="row.lead_id" @click="$emit('open', row.lead_id)">
          查看线索
        </button>
      </div>
    </li>
  </ol>
</template>
