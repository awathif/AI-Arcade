<template>
  <section class="side-panel">
    <div class="side-title"><span>LEADERBOARD</span><NuxtLink :to="boardUrl">FULL BOARD</NuxtLink></div>
    <p v-if="error" class="error-note" role="status">{{ error }}</p>
    <p v-else-if="entries === null" class="small-note">Loading standings…</p>
    <p v-else-if="!entries.length" class="empty-state">No scores yet.</p>
    <ol v-else class="feed-list">
      <li v-for="entry in entries" :key="entry.game_id" class="feed-item">
        {{ entry.rank }}. {{ entry.username }} <small>{{ entry.game_id }}</small>
        <span class="score-chip" style="float:right">{{ entry.score }}</span>
      </li>
    </ol>
  </section>
</template>

<script setup lang="ts">
import { apiMessage } from '~/composables/arcade'

interface Entry {
  rank: number
  username: string
  game_id: string
  score: number
}

const props = defineProps<{ game: 'mystery' | 'kitchen' | 'quiz', resultId?: string }>()
const boardUrl = computed(() => '/games/' + props.game + '/leaderboard')
const entries = ref<Entry[] | null>(null)
const error = ref('')
let requestNumber = 0

async function loadBoard() {
  const request = ++requestNumber
  error.value = ''
  try {
    const board = await $fetch<{ entries: Entry[] }>('/api/leaderboard/' + props.game)
    if (request === requestNumber) entries.value = board.entries.slice(0, 3)
  } catch (failure) {
    if (request === requestNumber) error.value = apiMessage(failure)
  }
}

onMounted(loadBoard)
watch(() => props.resultId, (id) => {
  if (id) void loadBoard()
})
</script>
