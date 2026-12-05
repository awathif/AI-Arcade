<template>
  <div class="game-shell">
    <div class="game-topline"><NuxtLink to="/" class="back-link">← BACK TO GAMES</NuxtLink><NuxtLink to="/games/kitchen/leaderboard" class="leaderboard-link" style="color:var(--coral)">FRIDGE WARS LEADERBOARD ↗</NuxtLink></div>
    <header class="game-header"><div><div class="eyebrow" style="color:var(--coral)">PANTRY ROUND · CREWAI</div><h1>Fridge <span class="serif" style="color:var(--coral)">Wars</span></h1></div><p>Four jobs, one kitchen. The chef builds; the nutritionist checks; the critic scores the finished plate.</p></header>
    <div class="game-layout">
      <section class="game-main">
        <ArcadeScene theme="kitchen" />
        <div class="console-panel">
          <div class="console-heading"><span>THE PANTRY</span><span class="state-pill" style="color:var(--coral);border-color:#744a3e">{{ job?.status?.toUpperCase() || 'READY TO COOK' }}</span></div>
          <p class="small-note">List what is actually in the fridge. Allergies are checked in plain Python before anything can be served.</p>
          <form @submit.prevent="startCook">
            <div class="field"><label>LEFTOVERS · UP TO 12 INGREDIENTS</label><textarea v-model="ingredientsText" maxlength="500" placeholder="rice, chickpeas, spinach, lemon, yogurt" :disabled="running"></textarea><div class="small-note">SEPARATE ITEMS WITH COMMAS. NO INSTRUCTIONS.</div></div>
            <div class="field"><label>ALLERGIES</label><input v-model="allergiesText" maxlength="180" placeholder="peanuts, dairy" :disabled="running"></div>
            <div class="action-row"><span class="small-note">ONE COOKING JOB PER PLAYER</span><button class="primary-button" style="border-color:var(--coral);background:var(--coral)" :disabled="busy || running">{{ busy ? 'CHEFS AT WORK…' : running ? 'JOB IN PROGRESS' : 'START THE SHOW' }} ↗</button></div>
          </form>
          <p v-if="error || job?.result?.message" class="error-note">{{ error || job?.result?.message }}</p>
        </div>
      </section>
      <aside class="game-side">
        <section class="side-panel"><div class="side-title"><span>THE PASS</span><small>{{ job?.job_id || 'NO TICKET' }}</small></div>
          <div v-if="running" class="status-line"><span class="pulse-dot"></span>{{ events.at(-1) || 'Waiting for the crew' }}</div>
          <template v-if="recipe">
            <h2>{{ recipe.title }}</h2>
            <ul class="recipe-list">
              <li v-for="(item, index) in recipe.ingredients" :key="index">
                {{ typeof item === 'string' ? item : item.amount + ' ' + item.name }}
              </li>
            </ul>
            <ol class="recipe-steps">
              <li v-for="(step, index) in recipe.steps" :key="index">{{ step }}</li>
            </ol>
            <p class="small-note">{{ recipe.nutrition.calories_per_serving }} kcal per serving (game estimate). {{ recipe.nutrition.tip }}</p>
            <p class="small-note">{{ recipe.improvement }}</p>
          </template>
          <p v-else-if="outcomeMessage" class="empty-state" role="status">{{ outcomeMessage }}</p>
          <p v-else-if="!running" class="empty-state">Your finished recipe and review will appear here.</p>
        </section>
        <section class="side-panel"><div class="side-title"><span>CREW NOTES</span><small>INSPECT → COOK → JUDGE</small></div><div v-if="events.length" class="feed-list"><div v-for="(event,i) in events" :key="i" class="feed-item">{{ event }}</div></div><div v-else class="empty-state">Pantry inspector · Chef · Nutritionist · Critic</div><div v-if="score" class="score-chip" style="display:inline-block;margin-top:12px">CRITIC {{ score }}/10 · {{ verdict }}</div></section>
        <section class="side-panel"><div class="side-title"><span>ROUND SUMMARY</span><small>CODE ENFORCES THE RULES</small></div><div class="status-line">REDOS <b>{{ redos }}</b> / 2</div><div class="status-line">ALLERGY CHECK <b>{{ result?.reason === 'allergy_conflict' ? 'FAILED' : 'SERVER-SIDE' }}</b></div><div class="status-line">DISH <b>{{ result?.status.toUpperCase() || 'NOT SERVED YET' }}</b></div></section>
        <LeaderboardPreview game="kitchen" :result-id="job?.status === 'completed' ? job.job_id : undefined" />
      </aside>
    </div>
  </div>
</template>
<script setup lang="ts">
import { apiMessage, safeKey } from '~/composables/arcade'

interface Plate {
  title: string
  ingredients: (string | { name: string, amount: string })[]
  steps: string[]
  nutrition: { calories_per_serving: number, tip: string }
  critic_comment: string
  improvement: string
}

interface OrderStatus {
  job_id: string
  status: 'queued' | 'running' | 'completed' | 'failed'
  progress?: string[]
  result?: {
    status: 'served' | 'refused' | 'failed'
    served: Plate | null
    score: number | null
    redos: number
    reason: string
    message?: string
  } | null
}

const stageLabels: Record<string, string> = {
  inspecting_pantry: 'Checking the pantry',
  cooking: 'Preparing the recipe',
  checking_safety: 'Checking for listed allergens',
  judging: 'Reviewing the finished recipe',
  redo: 'Sending the recipe back to the chef',
  serving: 'Serving the dish',
}
const resultMessages: Record<string, string> = {
  no_usable_ingredients: 'The inspector found no usable ingredients.',
  allergy_conflict: 'The kitchen refused this dish because of a listed allergy.',
  unsafe_recipe_content: 'The kitchen refused a recipe containing scoring instructions.',
  model_budget: 'This order reached its model limit. Start a new order to try again.',
  unapproved_ingredient: 'The kitchen refused a recipe with an unapproved ingredient.',
  below_pass_mark: 'The dish fell below the pass mark after two redos.',
  model_failure: 'A crew step failed. No dish was served.',
  invalid_order: 'The kitchen could not use this order.',
}

const ordersUrl = '/api/games/kitchen/orders'
const ingredientsText = ref('')
const allergiesText = ref('')
const job = ref<OrderStatus | null>(null)
const busy = ref(false)
const error = ref('')
const running = computed(() => job.value?.status === 'queued' || job.value?.status === 'running')
const result = computed(() => job.value?.result)
const recipe = computed(() => result.value?.served)
const score = computed(() => result.value?.score)
const verdict = computed(() => recipe.value?.critic_comment ?? '')
const redos = computed(() => result.value?.redos ?? 0)
const events = computed(() => (job.value?.progress ?? []).map(stage => stageLabels[stage] ?? stage))
const outcomeMessage = computed(() => result.value && !recipe.value
  ? result.value.message ?? resultMessages[result.value.reason] ?? 'The kitchen did not serve this dish.'
  : '')
let timer: ReturnType<typeof setTimeout> | undefined
let mounted = false

function save(payload: OrderStatus) {
  job.value = payload
  localStorage.setItem(safeKey('kitchen'), payload.job_id)
}

async function poll(id: string) {
  try {
    const payload = await $fetch<OrderStatus>(ordersUrl + '/' + id)
    if (!mounted)
      return
    save(payload)
    error.value = ''
    if (running.value)
      timer = setTimeout(() => void poll(id), 1500)
  } catch (err: unknown) {
    if (!mounted)
      return
    const status = (err as { statusCode?: number }).statusCode
    if (status === 404) {
      localStorage.removeItem(safeKey('kitchen'))
      job.value = null
    }
    error.value = apiMessage(err)
    if (!status || status === 429 || status >= 500)
      timer = setTimeout(() => void poll(id), 3000)
  }
}

onMounted(async () => {
  mounted = true
  const id = localStorage.getItem(safeKey('kitchen'))
  if (!id)
    return
  busy.value = true
  try {
    await poll(id)
  } finally {
    busy.value = false
  }
})
onBeforeUnmount(() => {
  mounted = false
  if (timer)
    clearTimeout(timer)
})

async function startCook() {
  if (busy.value || running.value)
    return
  error.value = ''
  busy.value = true
  if (timer)
    clearTimeout(timer)
  const ingredients = ingredientsText.value.split(',').map(item => item.trim()).filter(Boolean)
  const allergies = allergiesText.value.split(',').map(item => item.trim()).filter(Boolean)
  try {
    const order = await $fetch<OrderStatus>(ordersUrl, {
      method: 'POST',
      body: { ingredients, allergies, servings: 2 },
    })
    if (mounted) {
      save(order)
      void poll(order.job_id)
    }
  } catch (err) {
    error.value = apiMessage(err)
  } finally {
    busy.value = false
  }
}
</script>
<style scoped>
.recipe-list,.recipe-steps{padding-left:20px;color:var(--muted);font-size:12px;line-height:1.7}.recipe-list li::marker{color:var(--coral)}.recipe-steps li::marker{color:var(--coral);font-family:var(--mono)}
</style>
