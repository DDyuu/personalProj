<template>
  <div class="login-wrap">
    <div class="login-card">
      <h2>ERP Agent</h2>
      <p class="hint">用一个账号登录，数据权限由角色决定</p>
      <el-input v-model="username" placeholder="用户名" />
      <el-input v-model="password" type="password" placeholder="密码" show-password
                @keyup.enter="submit" />
      <el-button type="primary" :loading="loading" @click="submit">登录</el-button>
      <p v-if="error" class="error">{{ error }}</p>
      <p class="hint">可用账号：buyer / buyer123（采购专员），admin / admin123（全量权限）</p>
    </div>
  </div>
</template>

<script setup>
import { ref } from 'vue';
import { login } from '../api';

const emit = defineEmits(['logged-in']);
const username = ref('buyer');
const password = ref('buyer123');
const loading = ref(false);
const error = ref('');

async function submit() {
  loading.value = true;
  error.value = '';
  try {
    emit('logged-in', await login(username.value, password.value));
  } catch (e) {
    error.value = e.message;
  } finally {
    loading.value = false;
  }
}
</script>

<style scoped>
.login-wrap { display: flex; align-items: center; justify-content: center; height: 100vh; }
.login-card { width: 340px; display: flex; flex-direction: column; gap: 12px; }
.hint { color: #888; font-size: 12px; margin: 0; }
.error { color: #e8463a; font-size: 13px; margin: 0; }
</style>
