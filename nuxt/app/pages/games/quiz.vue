<template>
  <div class="game-shell">
    <div class="game-topline"><NuxtLink to="/" class="back-link">← BACK TO GAMES</NuxtLink><NuxtLink to="/games/quiz/leaderboard" class="leaderboard-link" style="color:var(--aqua)">QUIZ LEADERBOARD ↗</NuxtLink></div>
    <header class="game-header"><div><div class="eyebrow" style="color:var(--aqua)">FIVE-ROUND QUIZ</div><h1>Quiz <span class="serif" style="color:var(--aqua)">Showdown</span></h1></div><p>Five rounds. One question writer. Five agents in the panel. The answer key stays on the server.</p></header>
    <div class="game-layout">
      <section class="game-main">
        <ArcadeScene theme="quiz" />
        <div class="console-panel">
          <div class="console-heading">
            <span>THE QUESTION BOARD</span>
            <span v-if="game" class="round-track">
              <i v-for="n in game.rounds_total" :key="n" :class="{ done: n <= game.rounds_completed }"></i>
            </span>
          </div>
          <p v-if="error" class="error-note" role="alert">{{ error }}</p>
          <form v-if="!game" @submit.prevent="startShow">
            <div class="field">
              <label for="quiz-topic">QUIZ TOPIC</label>
              <input id="quiz-topic" v-model.trim="topic" minlength="2" maxlength="40" placeholder="Ocean science" required>
            </div>
            <button class="primary-button quiz-button" :disabled="busy">{{ busy ? 'LOADING…' : 'START THE SHOW' }}</button>
          </form>
          <template v-else-if="finished">
            <h2 class="question-text">Show complete</h2>
            <p>{{ game.player_score }} points over {{ game.rounds_completed }} rounds</p>
            <button class="text-button" @click="newShow">PLAY AGAIN</button>
          </template>
          <template v-else>
            <div class="status-line">
              ROUND {{ round?.number ?? game.rounds_completed + 1 }} OF {{ game.rounds_total }}
              <span v-if="round && !game.player_answered" class="score-chip" style="float:right">{{ clockLabel }}</span>
            </div>
            <h2 class="question-text">{{ round?.question ?? 'Waiting for the next question' }}</h2>
            <div v-if="round" class="choice-list">
              <button v-for="(option, index) in round.options" :key="index" class="choice-button"
                :class="{ selected: selected === index }" :aria-pressed="selected === index" :disabled="!canAnswer"
                @click="selected = index">
                <span class="kbd">{{ String.fromCharCode(65 + index) }}</span> &nbsp; {{ option }}
              </button>
            </div>
            <div class="action-row">
              <span v-if="game.player_answered" class="small-note">YOUR PICK IS LOCKED FOR THIS ROUND.</span>
              <span v-else-if="round && remainingMs > 0" class="small-note">ONE ANSWER PER ROUND.</span>
              <button v-if="round && !game.player_answered && remainingMs > 0" class="primary-button quiz-button"
                :disabled="!canAnswer || selected === null" @click="submitAnswer">LOCK ANSWER</button>
              <button v-else class="primary-button quiz-button" :disabled="busy" @click="nextRound">
                {{ busy ? 'LOADING…' : !round ? 'RETRY NEXT QUESTION' : round.number === game.rounds_total ? 'SEE FINAL SCORE' : 'NEXT QUESTION' }}
              </button>
            </div>
          </template>
        </div>
      </section>
      <aside class="game-side">
        <section class="side-panel">
          <div class="side-title"><span>SCOREBOARD</span><small>{{ finished ? 'FINAL' : 'SESSION' }}</small></div>
          <div class="feed-list">
            <div v-if="game" class="feed-item"><strong>You</strong><span class="score-chip" style="float:right">{{ game.player_score }}</span></div>
            <div v-for="(label, name) in panelNames" :key="name" class="feed-item">
              {{ label }}
              <span v-if="game" class="score-chip" style="float:right">{{ game.scoreboard[name] ?? 0 }}</span>
            </div>
          </div>
          <p v-if="game && game.rounds_completed" class="small-note">Panel responses last round: {{ game.last_panel.length }} of {{ Object.keys(panelNames).length }}</p>
        </section>
        <section v-if="game" class="side-panel">
          <div class="side-title"><span>ROUND RULES</span></div>
          <div class="status-line">CORRECT PICK <b>+{{ game.points_per_correct }} POINTS</b></div>
          <div v-if="round" class="status-line">ANSWER WINDOW <b>{{ round.answer_seconds }} + {{ round.grace_seconds }} SEC</b></div>
        </section>
        <LeaderboardPreview game="quiz" :result-id="finished ? game?.id : undefined" />
      </aside>
    </div>
  </div>
</template>

<script setup lang="ts">
import { apiMessage, safeKey } from '~/composables/arcade'

interface QuizRound {
  number: number
  question: string
  options: string[]
  answer_seconds: number
  grace_seconds: number
  remaining_ms: number
}

interface QuizState {
  id: string
  status: 'active' | 'finished'
  rounds_total: number
  rounds_completed: number
  round: QuizRound | null
  player_score: number
  player_answered: boolean
  scoreboard: Record<string, number>
  last_panel: string[]
  points_per_correct: number
}

const panelNames = {
  fact_checker: 'Fact checker',
  host: 'Host',
  rookie: 'Rookie',
  professor: 'Professor',
  joker: 'Joker',
}
const topic = ref('')
const game = ref<QuizState | null>(null)
const busy = ref(false)
const error = ref('')
const selected = ref<number | null>(null)
const remainingMs = ref(0)
let deadline = 0
let timer: ReturnType<typeof setInterval>

const round = computed(() => game.value?.round)
const finished = computed(() => game.value?.status === 'finished')
const canAnswer = computed(() => Boolean(round.value && !game.value?.player_answered && remainingMs.value > 0 && !busy.value))
const clockLabel = computed(() => {
  const graceMs = (round.value?.grace_seconds ?? 0) * 1000
  if (remainingMs.value === 0) return 'TIME EXPIRED'
  if (remainingMs.value <= graceMs) return String(Math.ceil(remainingMs.value / 1000)) + ' SEC GRACE'
  return String(Math.ceil((remainingMs.value - graceMs) / 1000)) + ' SEC'
})

function tick() {
  remainingMs.value = Math.max(0, deadline - performance.now())
}

function ingest(state: QuizState) {
  if (state.round?.number !== game.value?.round?.number) selected.value = null
  game.value = state
  localStorage.setItem(safeKey('quiz'), state.id)
  deadline = performance.now() + (state.round?.remaining_ms ?? 0)
  tick()
}

onMounted(async () => {
  timer = setInterval(tick, 100)
  const id = localStorage.getItem(safeKey('quiz'))
  if (!id) return
  busy.value = true
  try {
    ingest(await $fetch<QuizState>('/api/games/quiz/games/' + id))
  } catch {
    localStorage.removeItem(safeKey('quiz'))
  } finally {
    busy.value = false
  }
})
onBeforeUnmount(() => clearInterval(timer))

async function startShow() {
  busy.value = true
  error.value = ''
  try {
    ingest(await $fetch<QuizState>('/api/games/quiz/games', { method: 'POST', body: { topic: topic.value } }))
  } catch (e) {
    error.value = apiMessage(e)
  } finally {
    busy.value = false
  }
}

async function postRound(action: 'answer' | 'finish-round', body: Record<string, number>) {
  if (!game.value || busy.value) return
  const url = '/api/games/quiz/games/' + game.value.id
  busy.value = true
  error.value = ''
  try {
    ingest(await $fetch<QuizState>(url + '/' + action, { method: 'POST', body }))
  } catch (e) {
    error.value = apiMessage(e)
    try {
      ingest(await $fetch<QuizState>(url))
    } catch {
      // Keep the server's action error visible if the refresh also fails.
    }
  } finally {
    busy.value = false
  }
}

async function submitAnswer() {
  if (!canAnswer.value || !round.value || selected.value === null) return
  await postRound('answer', { choice: selected.value, round_number: round.value.number })
}

async function nextRound() {
  if (!game.value) return
  await postRound('finish-round', { round_number: round.value?.number ?? game.value.rounds_completed })
}

function newShow() {
  game.value = null
  selected.value = null
  error.value = ''
  deadline = 0
  localStorage.removeItem(safeKey('quiz'))
}
</script>
<style scoped>
.quiz-button{border-color:var(--aqua);background:var(--aqua)}
.question-text{font-family:var(--serif);font-size:clamp(21px,3vw,32px);line-height:1.25;font-weight:400;margin:12px 0 18px}.choice-button .kbd{display:inline-block;color:var(--aqua)}
</style>
