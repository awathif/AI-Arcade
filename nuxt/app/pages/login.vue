<template>
  <div class="auth-layout">
    <section class="auth-art">
      <div>
        <div class="eyebrow">NO QUARTERS NEEDED</div>
        <h1>Choose your<br>own <span>adventure.</span></h1>
        <p>Three AI-powered game worlds. One player account. All the backstage machinery stays behind the curtain.</p>
      </div>
      <div class="auth-scene" aria-hidden="true"></div>
    </section>
    <section class="auth-panel">
      <div class="auth-tabs">
        <button class="auth-tab" :class="{active: mode === 'login'}" @click="setMode('login')">SIGN IN</button>
        <button class="auth-tab" :class="{active: mode === 'register'}" @click="setMode('register')">CREATE ACCOUNT</button>
      </div>
      <template v-if="mode === 'forgot'">
        <h2>Find your way back.</h2><p>Enter your account email. If it matches, a reset link is on its way.</p>
      </template>
      <template v-else>
        <h2>{{ mode === 'register' ? 'Make a player account.' : 'Welcome back, player.' }}</h2>
        <p>{{ mode === 'register' ? 'Your high scores need somewhere to live.' : 'Pick up right where you left off.' }}</p>
      </template>
      <form @submit.prevent="submit">
        <div v-if="mode === 'register'" class="field"><label for="username">PLAYER NAME</label><input id="username" v-model="form.username" autocomplete="username" minlength="3" maxlength="20" placeholder="detective_01" required></div>
        <div class="field"><label for="email">EMAIL</label><input id="email" v-model.trim="form.email" autocomplete="email" type="email" maxlength="254" placeholder="you@example.com" required></div>
        <template v-if="mode !== 'forgot'">
          <div class="field"><label for="password">PASSWORD</label><input id="password" v-model="form.password" autocomplete="current-password" type="password" minlength="10" maxlength="256" placeholder="At least 10 characters" required></div>
          <div v-if="mode === 'register'" class="form-rules">
            <span :class="{ok: form.password.length >= 10}">{{ form.password.length >= 10 ? '✓' : '○' }} 10+ characters</span>
            <span :class="{ok: form.password.length <= 256 && form.password.length > 0}">{{ form.password.length <= 256 && form.password.length > 0 ? '✓' : '○' }} Under 257 chars</span>
            <span :class="{ok: form.password.length > 0 && !common}">{{ form.password.length > 0 && !common ? '✓' : '○' }} Not a common password</span>
            <span :class="{ok: form.password.length > 0 && !identityMatch}">{{ form.password.length > 0 && !identityMatch ? '✓' : '○' }} Not your email/name</span>
          </div>
          <div v-if="mode === 'register'" class="field"><label for="passwordAgain">TYPE IT AGAIN</label><input id="passwordAgain" v-model="form.password_again" autocomplete="new-password" type="password" maxlength="256" placeholder="Repeat your password" required></div>
        </template>
        <p v-if="message" :class="success ? 'success-note' : 'error-note'" role="status">{{ message }}</p>
        <div class="form-row">
          <button class="primary-button" type="submit" :disabled="busy">{{ busy ? 'PLEASE WAIT…' : mode === 'register' ? 'CREATE ACCOUNT' : mode === 'forgot' ? 'SEND RESET LINK' : 'SIGN IN' }} <span>↗</span></button>
          <button v-if="mode === 'login' && passwordReset" class="text-button" type="button" @click="setMode('forgot')">FORGOT PASSWORD?</button>
          <button v-else-if="mode === 'forgot'" class="text-button" type="button" @click="setMode('login')">BACK TO SIGN IN</button>
        </div>
      </form>
      <p v-if="mode === 'login' && !passwordReset" class="small-note">Password reset is off.</p>
      <div class="small-note" style="margin-top:22px">PASSWORDS ARE STORED AS ARGON2 HASHES. NO KEY OR PASSWORD GOES TO THE BROWSER'S LOCAL STORAGE.</div>
    </section>
  </div>
</template>
<script setup lang="ts">
definePageMeta({ layout: 'default' })
const { data: health } = await useFetch<{ password_reset: boolean }>('/api/health', { server: false })
const passwordReset = computed(() => health.value?.password_reset !== false)
const mode = ref<'login' | 'register' | 'forgot'>('login')
const busy = ref(false)
const message = ref('')
const success = ref(false)
const form = reactive({ email: '', username: '', password: '', password_again: '' })
const common = computed(() => ['password123', '1234567890', 'qwertyuiop', 'letmein123', 'iloveyou123'].includes(form.password.toLowerCase()))
const identityMatch = computed(() => [form.email, form.username].some(value => value && form.password.toLowerCase() === value.toLowerCase()))
function setMode(next: 'login' | 'register' | 'forgot') { mode.value = next; message.value = ''; success.value = false }
async function submit() {
  busy.value = true; message.value = ''; success.value = false
  try {
    if (mode.value === 'register') {
      if (form.password.length < 10 || form.password.length > 256 || common.value || identityMatch.value) throw new Error('Check the password rules before creating your account.')
      if (form.password !== form.password_again) throw new Error('The passwords do not match.')
      await $fetch('/api/auth/register', { method: 'POST', body: { email: form.email, username: form.username, password: form.password, password_again: form.password_again } })
      await $fetch('/api/auth/login', { method: 'POST', body: { email: form.email, password: form.password } })
      await navigateTo('/')
      return
    }
    if (mode.value === 'forgot') {
      const result: any = await $fetch('/api/auth/forgot', { method: 'POST', body: { email: form.email } })
      message.value = result.message; success.value = true
    } else {
      await $fetch('/api/auth/login', { method: 'POST', body: { email: form.email, password: form.password } })
      await navigateTo('/')
    }
  } catch (error: unknown) {
    message.value = error instanceof Error && !('data' in error) ? error.message : apiMessage(error)
  }
  finally { busy.value = false }
}
</script>
