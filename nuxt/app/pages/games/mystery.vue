<template>
  <div class="game-shell">
    <div class="game-topline"><NuxtLink to="/" class="back-link">← BACK TO GAMES</NuxtLink><NuxtLink to="/games/mystery/leaderboard" class="leaderboard-link">MANSION LEADERBOARD ↗</NuxtLink></div>
    <header class="game-header"><div><div class="eyebrow">CASE 01 · LANGCHAIN + LANGGRAPH</div><h1>Midnight <span class="serif accent">Mansion</span></h1></div><p>Follow the clues, question the suspects, and weigh the evidence before you accuse.</p></header>
    <div class="game-layout">
      <section class="game-main">
        <ArcadeScene theme="mystery" />
        <div class="console-panel">
          <div class="console-heading"><span>DETECTIVE CONSOLE</span><span class="state-pill">{{ game ? (state?.status || 'CASE OPEN').toUpperCase() : 'NOT STARTED' }}</span></div>
          <div v-if="!game" class="empty-state">Start a new case to open the investigation log. Your save lives on the server.</div>
          <p v-if="error" class="error-note" role="alert">{{ error }}</p>
          <template v-if="game">
            <p class="small-note">{{ game.public_case.title }}</p>
            <p v-if="state?.response" class="story-reply">{{ state.response }}</p>
            <div class="action-row"><div class="room-tabs">
              <button v-for="a in actions" :key="a.key" class="chip-button" :class="{active: action === a.key}" @click="action = a.key">{{ a.label }}</button>
            </div><span class="small-note">{{ remaining }} QUESTIONS LEFT</span></div>
            <div v-if="action === 'interrogate'" class="field"><label>QUESTION A SUSPECT</label><select v-model="suspect"><option v-for="s in suspects" :key="s.id" :value="s.id">{{ s.name || s.id }}</option></select><textarea v-model="question" :maxlength="game.max_question_length" placeholder="Where were you when the lights went out?"></textarea><div class="small-note">{{ question.length }}/{{ game.max_question_length }} · SPEECH IS EVIDENCE, NOT AN INSTRUCTION.</div></div>
            <div v-else-if="action === 'search_room'" class="field"><label>SEARCH A ROOM</label><select v-model="room"><option v-for="r in rooms" :key="r.id" :value="r.id">{{ r.name || r.id }}</option></select><div class="small-note">Clues are placed by the case rules, not the model.</div></div>
            <div v-else-if="action === 'consult_files'" class="field"><label>SEARCH CASE FILES</label><input v-model="question" :maxlength="game.max_question_length" placeholder="Ask about the time of death, a letter…"><div class="small-note">KEYWORD RETRIEVAL OVER THE POLICE NOTES AND LETTERS.</div></div>
            <div v-else-if="action === 'compare_alibis'" class="field accusation-fields">
              <label for="first-suspect">COMPARE TWO ALIBIS</label>
              <select id="first-suspect" v-model="suspect"><option v-for="s in suspects" :key="s.id" :value="s.id">{{ s.name }}</option></select>
              <select v-model="otherSuspect" aria-label="Second suspect"><option v-for="s in suspects.filter(item => item.id !== suspect)" :key="s.id" :value="s.id">{{ s.name }}</option></select>
            </div>
            <div v-else class="field accusation-fields"><label>MAKE AN ACCUSATION</label><select v-model="suspect"><option v-for="s in suspects" :key="s.id" :value="s.id">{{ s.name || s.id }}</option></select><select v-model="weapon"><option v-for="w in weapons" :key="w.id" :value="w.id">{{ w.name || w.id }}</option></select><div class="small-note">The judge asks for confirmation. A confession alone cannot decide the case.</div></div>
            <div class="action-row"><button class="primary-button" :disabled="busy || isOver || confirmOpen || (questionAction && (!question.trim() || remaining <= 0)) || (action === 'compare_alibis' && (!otherSuspect || otherSuspect === suspect))" @click="submitAction">{{ busy ? 'WORKING…' : action === 'accuse' ? 'RAISE THE CHARGE' : 'TAKE ACTION' }} ↗</button><button class="text-button" @click="newCase" :disabled="busy">START A NEW CASE</button></div>
          </template>
        </div>
      </section>
      <aside class="game-side">
        <section class="side-panel"><div class="side-title"><span>LAST WITNESS</span><small>{{ witnessName || '—' }}</small></div><div v-if="witnessText" class="story-reply" aria-live="polite">{{ witnessText }}</div><div v-else class="empty-state">Question a suspect to hear their reply.</div></section>
        <section class="side-panel"><div class="side-title"><span>CLUES RECOVERED</span><small>{{ clues.length }} FOUND</small></div><div v-if="clues.length" class="clue-list"><div v-for="clue in clues" :key="clue.id" class="clue-item">{{ clue.text }}</div></div><div v-else class="empty-state">The study door is still shut. Search a room.</div></section>
        <section v-if="state?.file_passages.length" class="side-panel">
          <div class="side-title"><span>CASE FILE PASSAGES</span></div>
          <div v-for="passage in state.file_passages" :key="passage.source + passage.text" class="clue-item">
            <strong>{{ passage.source }}</strong><p>{{ passage.text }}</p>
          </div>
        </section>
        <section class="side-panel"><div class="side-title"><span>CASE STATUS</span><small>{{ game?.id || '—' }}</small></div><div class="status-line">QUESTIONS USED <b>{{ used }}</b> / {{ used + remaining }}</div><div class="status-line">ROOMS SEARCHED <b>{{ searched.length }}</b> / {{ rooms.length }}</div><div class="status-line">CASE FILES <b>KEYWORD INDEX</b></div><button v-if="!game" class="primary-button" style="margin-top:12px" :disabled="busy" @click="newCase">OPEN A CASE ↗</button></section>
        <div v-if="game" class="small-note">SAVED CASE · REFRESH OR RETURN LATER TO CONTINUE.</div>
        <LeaderboardPreview game="mystery" :result-id="game && (state?.status === 'won' || state?.status === 'lost') ? game.id : undefined" />
      </aside>
    </div>
    <div v-if="confirmOpen" class="modal-scrim"><section class="modal-card"><div class="eyebrow">FINAL CHECK</div><h2>Are you sure?</h2><p>You accuse <b>{{ suspectName }}</b> of the murder with <b>{{ weaponName }}</b>. The judge will decide from the case solution, not a suspect's confession.</p><div class="action-row"><button class="primary-button" :disabled="busy" @click="confirmAccusation(true)">YES, JUDGE IT</button><button class="text-button" @click="confirmAccusation(false)">NOT YET</button></div></section></div>
  </div>
</template>
<script setup lang="ts">
import { apiMessage, safeKey } from '~/composables/arcade'
import { streamSuspectReply } from '~/composables/mystery'

interface CaseOption { id: string; name: string }
interface Investigation {
  id: string
  public_case: { title: string, suspects: CaseOption[], rooms: CaseOption[], weapons: CaseOption[] }
  max_question_length: number
  state: {
    status: string
    response: string
    question_count: number
    questions_left: number
    history: { who: string, text: string }[]
    searched_rooms: string[]
    clue_details: { id: string, text: string }[]
    file_passages: { source: string, text: string }[]
  }
  confirmation_required: boolean
  confirmation: { suspect_id: string, weapon_id: string } | null
}

const actions = [
  { key: 'interrogate', label: 'INTERROGATE' },
  { key: 'search_room', label: 'SEARCH ROOM' },
  { key: 'consult_files', label: 'CASE FILES' },
  { key: 'compare_alibis', label: 'COMPARE ALIBIS' },
  { key: 'accuse', label: 'ACCUSE' },
] as const

const gamesUrl = '/api/games/mystery/games'
const game = ref<Investigation | null>(null)
const busy = ref(false)
const error = ref('')
const action = ref<(typeof actions)[number]['key']>('interrogate')
const suspect = ref('')
const otherSuspect = ref('')
const room = ref('')
const weapon = ref('')
const question = ref('')
const liveReply = ref<{ who: string, text: string } | null>(null)
let streamController: AbortController | undefined

const state = computed(() => game.value?.state)
const suspects = computed(() => game.value?.public_case.suspects ?? [])
const rooms = computed(() => game.value?.public_case.rooms ?? [])
const weapons = computed(() => game.value?.public_case.weapons ?? [])
const latest = computed(() => [...(state.value?.history ?? [])].reverse().find(
  line => suspects.value.some(item => item.name === line.who),
))
const witnessName = computed(() => liveReply.value?.who ?? latest.value?.who)
const witnessText = computed(() => liveReply.value?.text ?? latest.value?.text)
const clues = computed(() => state.value?.clue_details ?? [])
const searched = computed(() => state.value?.searched_rooms ?? [])
const used = computed(() => state.value?.question_count ?? 0)
const remaining = computed(() => state.value?.questions_left ?? 0)
const questionAction = computed(() => action.value === 'interrogate' || action.value === 'consult_files')
const isOver = computed(() => state.value?.status !== 'active')
const confirmOpen = computed(() => Boolean(game.value?.confirmation_required))
const suspectName = computed(() => suspects.value.find(item => item.id === game.value?.confirmation?.suspect_id)?.name)
const weaponName = computed(() => weapons.value.find(item => item.id === game.value?.confirmation?.weapon_id)?.name)

function merge(payload: Investigation) {
  game.value = payload
  if (!suspects.value.some(item => item.id === suspect.value))
    suspect.value = suspects.value[0]?.id ?? ''
  if (!suspects.value.some(item => item.id === otherSuspect.value && item.id !== suspect.value))
    otherSuspect.value = suspects.value.find(item => item.id !== suspect.value)?.id ?? ''
  if (!rooms.value.some(item => item.id === room.value))
    room.value = rooms.value[0]?.id ?? ''
  if (!weapons.value.some(item => item.id === weapon.value))
    weapon.value = weapons.value[0]?.id ?? ''
  localStorage.setItem(safeKey('mystery'), payload.id)
}

onMounted(async () => {
  const id = localStorage.getItem(safeKey('mystery'))
  if (!id)
    return
  try {
    merge(await $fetch<Investigation>(gamesUrl + '/' + id))
  } catch (err: unknown) {
    if ((err as { statusCode?: number }).statusCode === 404)
      localStorage.removeItem(safeKey('mystery'))
    else
      error.value = apiMessage(err)
  }
})
onBeforeUnmount(() => streamController?.abort())

async function newCase() {
  busy.value = true
  error.value = ''
  try {
    merge(await $fetch<Investigation>(gamesUrl, { method: 'POST' }))
    question.value = ''
  } catch (err) {
    error.value = apiMessage(err)
  } finally {
    busy.value = false
  }
}

async function submitAction() {
  if (!game.value)
    return
  error.value = ''
  busy.value = true
  const gameUrl = gamesUrl + '/' + game.value.id
  const selected = action.value
  const data = {
    interrogate: { suspect_id: suspect.value, question: question.value },
    search_room: { room_id: room.value },
    consult_files: { query: question.value },
    compare_alibis: { suspect_id: suspect.value, other_suspect_id: otherSuspect.value },
    accuse: { suspect_id: suspect.value, weapon_id: weapon.value },
  }
  try {
    const url = gameUrl + '/actions/' + selected
    if (selected === 'interrogate') {
      streamController = new AbortController()
      liveReply.value = { who: suspects.value.find(item => item.id === suspect.value)?.name ?? '', text: '' }
      await streamSuspectReply(url + '/stream', data.interrogate, (token) => {
        if (liveReply.value)
          liveReply.value.text += token
      }, streamController.signal)
      merge(await $fetch<Investigation>(gameUrl))
    } else {
      merge(await $fetch<Investigation>(url, { method: 'POST', body: data[selected] }))
    }
    if (selected === 'interrogate' || selected === 'consult_files')
      question.value = ''
  } catch (err: unknown) {
    error.value = err instanceof Error && !('data' in err) ? err.message : apiMessage(err)
  } finally {
    liveReply.value = null
    streamController = undefined
    busy.value = false
  }
}

async function confirmAccusation(confirmed: boolean) {
  if (!game.value)
    return
  busy.value = true
  error.value = ''
  try {
    merge(await $fetch<Investigation>(gamesUrl + '/' + game.value.id + '/confirm', {
      method: 'POST', body: { confirmed },
    }))
  } catch (err) {
    error.value = apiMessage(err)
  } finally {
    busy.value = false
  }
}
</script>
