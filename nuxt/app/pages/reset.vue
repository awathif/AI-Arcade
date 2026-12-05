<template>
  <div class="auth-layout">
    <section class="auth-art"><div><div class="eyebrow">ACCOUNT RECOVERY</div><h1>Back in the<br><span>game.</span></h1><p>Reset links are single-use, expire in 30 minutes, and are never stored in plain text.</p></div><div class="auth-scene" aria-hidden="true"></div></section>
    <section class="auth-panel">
      <div class="eyebrow" style="margin-bottom:15px">PASSWORD RESET</div><h2>Set a new password.</h2><p>Choose a password that meets the rules shown here.</p>
      <form @submit.prevent="submit">
        <div class="field"><label for="newpw">NEW PASSWORD</label><input id="newpw" v-model="password" type="password" autocomplete="new-password" minlength="10" maxlength="256" required></div>
        <div class="field"><label for="again">TYPE IT AGAIN</label><input id="again" v-model="again" type="password" autocomplete="new-password" maxlength="256" required></div>
        <div class="form-rules"><span :class="{ok: password.length >= 10}">{{ password.length >= 10 ? '✓' : '○' }} 10+ characters</span><span :class="{ok: password.length <= 256 && !!password}">{{ password.length <= 256 && password ? '✓' : '○' }} Under 257 chars</span><span :class="{ok: password && !common}">{{ password && !common ? '✓' : '○' }} Not common</span><span :class="{ok: password && password === again}">{{ password && password === again ? '✓' : '○' }} Passwords match</span></div>
        <p v-if="message" :class="success ? 'success-note' : 'error-note'" role="status">{{ message }}</p>
        <button class="primary-button" :disabled="busy || !token">{{ busy ? 'UPDATING…' : 'UPDATE PASSWORD' }} ↗</button>
      </form>
      <NuxtLink class="text-button" to="/login" style="display:inline-block;margin-top:18px">BACK TO SIGN IN</NuxtLink>
    </section>
  </div>
</template>
<script setup lang="ts">
const token = ref('')
const password = ref('')
const again = ref('')
const message = ref('')
const success = ref(false)
const busy = ref(false)
const common = computed(() => ['password123', '1234567890', 'qwertyuiop', 'letmein123', 'iloveyou123'].includes(password.value.toLowerCase()))
onMounted(() => {
  const match = location.hash.match(/(?:^#|&)token=([^&]+)/)
  token.value = match ? decodeURIComponent(match[1]) : ''
  if (!token.value) message.value = 'This reset link is missing its one-time token.'
})
async function submit() {
  message.value = ''; success.value = false; busy.value = true
  try {
    if (password.value !== again.value) throw new Error('The passwords do not match.')
    if (password.value.length < 10 || password.value.length > 256 || common.value) throw new Error('Check the password rules before continuing.')
    const result: any = await $fetch('/api/auth/reset', { method: 'POST', body: { token: token.value, password: password.value } })
    message.value = result.message; success.value = true; token.value = ''
    history.replaceState(null, '', '/reset')
  } catch (error: any) { message.value = error?.data?.message || error.message || 'The link could not be used.' }
  finally { busy.value = false }
}
</script>
