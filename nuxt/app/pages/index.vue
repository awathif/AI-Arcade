<template>
  <div class="page-wrap">
    <section class="page-heading">
      <div class="eyebrow">ARCADE SELECT · PLAYER {{ player?.game_id || '...' }}</div>
      <h1 class="display-title">Pick your <span class="serif accent">world.</span></h1>
      <p>Three rooms are lit. Each one plays by its own rules, keeps its own scoreboard, and puts AI agents on the stage — not in charge of the outcome.</p>
    </section>
    <section class="game-grid" aria-label="Choose a game">
      <article class="game-card">
        <div class="card-top"><span>01 / DETECTIVE</span><span class="card-index">CASE FILE · OPEN</span></div>
        <div class="card-visual"><div class="visual-mark mark-mansion"></div></div>
        <div class="card-copy"><h2>Midnight Mansion</h2><p>Question suspects. Find the clues. Make one accusation you can defend.</p></div>
        <div class="card-bottom"><span class="framework-tag">LANGCHAIN + LANGGRAPH</span><NuxtLink class="play-link" to="/games/mystery">ENTER CASE <span>↗</span></NuxtLink></div>
      </article>
      <article class="game-card">
        <div class="card-top"><span>02 / COOKING SHOW</span><span class="card-index">PANTRY · READY</span></div>
        <div class="card-visual"><div class="visual-mark mark-kitchen"></div></div>
        <div class="card-copy"><h2>Fridge Wars</h2><p>Turn leftovers into a dish. A chef, nutritionist and critic have opinions.</p></div>
        <div class="card-bottom"><span class="framework-tag">CREWAI</span><NuxtLink class="play-link" style="border-color:var(--coral);background:var(--coral)" to="/games/kitchen">TAKE THE STAGE <span>↗</span></NuxtLink></div>
      </article>
      <article class="game-card">
        <div class="card-top"><span>03 / QUIZ SHOW</span><span class="card-index">ROUND 01 · LIVE</span></div>
        <div class="card-visual"><div class="visual-mark mark-quiz"></div></div>
        <div class="card-copy"><h2>Quiz Showdown</h2><p>Answer the same question as the panel. The answer key stays offstage.</p></div>
        <div class="card-bottom"><span class="framework-tag">GOOGLE ADK</span><NuxtLink class="play-link" style="border-color:var(--aqua);background:var(--aqua)" to="/games/quiz">JOIN THE SHOW <span>↗</span></NuxtLink></div>
      </article>
    </section>
    <section class="picker-bottom">
      <span class="small-note">YOUR SCORES STAY SEPARATE · EACH GAME HAS ITS OWN TOP 10</span>
      <span class="small-note">MODEL WORDS. CODE MAKES THE CALL.</span>
    </section>
  </div>
</template>
<script setup lang="ts">
const player = ref<any>(null)
onMounted(async () => { try { player.value = await $fetch('/api/me') } catch { player.value = null } })
</script>
<style scoped>
.picker-bottom{display:flex;justify-content:space-between;gap:15px;margin-top:30px;padding-top:14px;border-top:1px solid var(--line)}
@media(max-width:600px){.picker-bottom{flex-direction:column}}
</style>
