<template>
  <div class="game-shell">
    <div class="game-topline"><NuxtLink :to="`/games/${game}`" class="back-link">← BACK TO {{ titles[game] || 'GAME' }}</NuxtLink><NuxtLink to="/" class="leaderboard-link">ALL GAMES ↗</NuxtLink></div>
    <div class="page-wrap leaderboard-page">
      <div class="eyebrow">SEPARATE BOARD · TOP 10</div>
      <h1 class="display-title">{{ titles[game] || 'Game' }}<br><span class="serif accent">leaderboard.</span></h1>
      <p class="muted">{{ data?.ranking_rule || 'Scores are recorded by the server when a game finishes.' }}</p>
      <section class="side-panel board-panel">
        <div class="side-title"><span>HIGH SCORES</span><small>{{ data?.entries?.length || 0 }} PLAYERS</small></div>
        <p v-if="error" class="error-note">{{ error }}</p>
        <table v-else class="leaderboard-table"><thead><tr><th>RANK</th><th>PLAYER</th><th>GAME ID</th><th>SCORE</th></tr></thead><tbody><tr v-for="entry in data?.entries || []" :key="entry.game_id" :class="{me: entry.game_id === data?.my_rank?.game_id}"><td>{{ String(entry.rank).padStart(2,'0') }}</td><td>{{ entry.username }}</td><td>{{ entry.game_id }}</td><td>{{ entry.score }}</td></tr><tr v-if="!data?.entries?.length"><td colspan="4" class="empty-state">No scores yet. Be the first to finish a game.</td></tr></tbody></table>
        <div v-if="data?.my_rank && !data.entries?.some((e:any)=>e.game_id===data.my_rank.game_id)" class="my-rank"><span>YOUR RANK</span><b>#{{ data.my_rank.rank }} · {{ data.my_rank.username }}</b><small>{{ data.my_rank.game_id }} · {{ data.my_rank.score }} PTS</small></div>
      </section>
    </div>
  </div>
</template>
<script setup lang="ts">
import { apiMessage } from '~/composables/arcade'
const route=useRoute();const game=String(route.params.game);const titles:Record<string,string>={mystery:'Midnight Mansion',kitchen:'Fridge Wars',quiz:'Quiz Showdown'}
const data=ref<any>(null);const error=ref('')
if(!titles[game])throw createError({statusCode:404,statusMessage:'Leaderboard not found'})
onMounted(async()=>{try{data.value=await $fetch(`/api/leaderboard/${game}`)}catch(e:any){error.value=apiMessage(e)}})
</script>
<style scoped>
.leaderboard-page{max-width:740px}.board-panel{margin-top:32px}.my-rank{display:flex;align-items:center;gap:14px;margin-top:18px;padding:14px 9px;border-top:1px solid var(--acid);color:var(--acid);font:10px var(--mono)}.my-rank small{margin-left:auto;color:var(--muted)}
</style>
