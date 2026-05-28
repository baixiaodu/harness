<template>
  <div class="login-page">
    <div class="login-bg" />
    <main class="login-content">
      <div class="login-brand">
        <span class="login-logo">R</span>
        <h1 class="login-title">Ralph Dashboard</h1>
      </div>
      <a-card class="login-card" :bordered="false">
        <h2 class="login-card-title">Platform Login</h2>
        <a-form layout="vertical" @submit.prevent="handleLogin">
          <a-form-item label="Email">
            <a-input v-model:value="email" placeholder="user@example.com" />
          </a-form-item>
          <a-form-item label="Password">
            <a-input-password v-model:value="password" placeholder="password" />
          </a-form-item>
          <a-alert v-if="error" type="error" :message="error" style="margin-bottom: 16px" />
          <a-button type="primary" html-type="submit" :loading="loading" block size="large">
            Login
          </a-button>
        </a-form>
      </a-card>
    </main>
  </div>
</template>

<script setup lang="ts">
import { ref } from 'vue'
import { useRouter, useRoute } from 'vue-router'
import * as api from '@/api/platform-client'

const router = useRouter()
const route = useRoute()

const email = ref('')
const password = ref('')
const error = ref('')
const loading = ref(false)

async function handleLogin() {
  error.value = ''
  loading.value = true
  try {
    await api.login(email.value, password.value)
    const redirect = route.query.redirect as string || '/platform'
    router.push(redirect)
  } catch (e: any) {
    error.value = e.response?.data?.detail || e.message || 'Login failed'
  } finally {
    loading.value = false
  }
}
</script>

<style scoped>
.login-page {
  min-height: 100vh;
  display: flex;
  align-items: center;
  justify-content: center;
  background: #05070b;
  position: relative;
  overflow: hidden;
}

.login-bg {
  position: absolute;
  inset: 0;
  background:
    radial-gradient(ellipse 80% 50% at 50% -20%, rgba(33, 113, 204, 0.15), transparent),
    radial-gradient(ellipse 60% 40% at 80% 80%, rgba(0, 136, 75, 0.08), transparent);
  pointer-events: none;
}

.login-content {
  position: relative;
  z-index: 1;
  width: 100%;
  max-width: 400px;
  padding: 24px;
}

.login-brand {
  display: flex;
  align-items: center;
  justify-content: center;
  gap: 12px;
  margin-bottom: 40px;
}

.login-logo {
  width: 40px;
  height: 40px;
  background: linear-gradient(135deg, #2171CC, #00884B);
  border-radius: 12px;
  display: flex;
  align-items: center;
  justify-content: center;
  color: #fff;
  font-size: 18px;
  font-weight: 700;
}

.login-title {
  color: #fff;
  font-size: 22px;
  font-weight: 600;
  margin: 0;
  letter-spacing: -0.02em;
}

.login-card {
  background: rgba(255, 255, 255, 0.04) !important;
  border: 1px solid rgba(255, 255, 255, 0.08) !important;
  border-radius: 20px !important;
  backdrop-filter: blur(16px);
}

.login-card :deep(.ant-card-body) {
  padding: 32px;
}

.login-card-title {
  color: #fff;
  font-size: 18px;
  font-weight: 600;
  margin: 0 0 24px;
}

.login-content :deep(.ant-input),
.login-content :deep(.ant-input-affix-wrapper),
.login-content :deep(.ant-input-password) {
  background: rgba(255, 255, 255, 0.05);
  border: 1px solid rgba(255, 255, 255, 0.1);
  border-radius: 12px;
  color: #fff;
}

.login-content :deep(.ant-input::placeholder) {
  color: rgba(255, 255, 255, 0.3);
}

.login-content :deep(.ant-form-item-label > label) {
  color: rgba(255, 255, 255, 0.7);
}

.login-content :deep(.ant-btn-primary) {
  background: #fff;
  color: #0a0d12;
  border-radius: 12px;
  border: none;
  font-weight: 600;
  height: 44px;
}

.login-content :deep(.ant-btn-primary:hover) {
  background: rgba(255, 255, 255, 0.92);
}

.login-content :deep(.ant-alert-error) {
  background: rgba(199, 76, 61, 0.12);
  border: 1px solid rgba(199, 76, 61, 0.25);
  color: #f87171;
  border-radius: 10px;
}
</style>
