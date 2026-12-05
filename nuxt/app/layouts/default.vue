<template>
  <div class="app-shell">
    <header class="topbar">
      <NuxtLink to="/" class="brand" aria-label="AI Arcade home">
        <span class="brand-mark"><i></i><i></i><i></i></span>
        <span>AI <b>ARCADE</b></span>
      </NuxtLink>
      <div class="topbar-right">
        <span v-if="player" class="player-tag"><span class="live-dot"></span>{{ player.username }} <small>{{ player.game_id }}</small></span>
        <button v-if="player" class="quiet-button" @click="signOut">SIGN OUT <span>↗</span></button>
      </div>
    </header>
    <main><slot /></main>
    <footer class="footer"><span>LOCAL PLAYER BUILD · AI ARCADE</span><span>THREE GAMES. ONE COIN.</span></footer>
  </div>
</template>
<script setup lang="ts">
const route = useRoute()
const player = ref<{ username: string; game_id: string } | null>(null)
async function loadPlayer() {
  if (route.path === '/login' || route.path === '/reset') { player.value = null; return }
  try { player.value = await $fetch('/api/me') }
  catch { player.value = null }
}
watch(() => route.path, loadPlayer, { immediate: true })
async function signOut() {
  try { await $fetch('/api/auth/logout', { method: 'POST' }) } finally {
    player.value = null
    await navigateTo('/login')
  }
}
</script>
