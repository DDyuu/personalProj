<template>
  <div class="login" :class="{ 'is-animated': animated }">
    <section class="brand-panel">
      <div class="brand-top">
        <div class="mark" aria-hidden="true">E<i>/</i>A</div>
        <span>ERP Agent</span>
      </div>

      <div class="brand-main">
        <p class="kicker light">Procurement intelligence</p>
        <h1>
          <span class="brand-line">把采购流程，</span>
          <span class="brand-line"><em>变成可对话的秩序。</em></span>
        </h1>
        <p class="lead">
          语义取数、单据抽取、业务追踪与供应商风险复核，
          统一在一个只读智能层里。
        </p>

        <ul class="capabilities">
          <li>
            <span>01</span>
            <div>
              <strong>语义取数</strong>
              <small>自然语言 → 受控查询 → 口径说明</small>
            </div>
          </li>
          <li>
            <span>02</span>
            <div>
              <strong>单据抽取</strong>
              <small>识别、追问、人工确认后才写入</small>
            </div>
          </li>
          <li>
            <span>03</span>
            <div>
              <strong>风险复核</strong>
              <small>交期、价差、发票差异横向扫描</small>
            </div>
          </li>
        </ul>
      </div>

      <div class="brand-foot">
        <span>Read-only agent layer</span>
        <i></i>
        <span>Local console</span>
      </div>
    </section>

    <section class="form-panel">
      <div class="form-card">
        <p class="kicker">Secure access</p>
        <h2>登录控制台</h2>
        <p class="hint">数据权限由角色决定，登录后自动加载部门范围。</p>

        <label class="field-label" for="login-user">用户名</label>
        <el-input id="login-user" v-model="username" size="large"
                  placeholder="用户名" autocomplete="username" />

        <label class="field-label" for="login-pass">密码</label>
        <el-input id="login-pass" v-model="password" type="password" size="large"
                  placeholder="密码" show-password autocomplete="current-password"
                  @keyup.enter="submit" />

        <el-button class="submit" type="primary" size="large" :loading="loading"
                   @click="submit">
          进入控制台
        </el-button>

        <p v-if="error" class="error-text">{{ error }}</p>

        <div class="accounts">
          <span class="accounts-label">演示账号</span>
          <div class="account-row">
            <button type="button" @click="fill('buyer', 'buyer123')">
              <strong>buyer</strong>
              <span>采购专员</span>
            </button>
            <button type="button" @click="fill('admin', 'admin123')">
              <strong>admin</strong>
              <span>全量权限</span>
            </button>
          </div>
        </div>
      </div>

      <p class="form-foot">只读查询 · 写操作需人工确认 · 审计全程留痕</p>
    </section>
  </div>
</template>

<script setup>
import { onMounted, onUnmounted, ref } from 'vue';
import { login } from '../api';

const emit = defineEmits(['logged-in']);
const username = ref('buyer');
const password = ref('buyer123');
const loading = ref(false);
const error = ref('');

// 启动动效开关：等主进程确认窗口已显示后再打开，避免动画在隐藏窗口里播完
const animated = ref(false);
let stopWindowShown = null;
let animateFallback = null;

onMounted(() => {
  const api = window.erpWindow;
  if (!api?.rendererReady) {
    // 浏览器调试模式没有主进程回执，挂载后直接播放
    requestAnimationFrame(() => {
      animated.value = true;
    });
    return;
  }
  stopWindowShown = api.onWindowShown(() => {
    animated.value = true;
  });
  api.rendererReady();
  // 兜底：回执丢失时也要让内容可见
  animateFallback = setTimeout(() => {
    animated.value = true;
  }, 1200);
});

onUnmounted(() => {
  if (stopWindowShown) stopWindowShown();
  if (animateFallback) clearTimeout(animateFallback);
});

function fill(user, pass) {
  username.value = user;
  password.value = pass;
  error.value = '';
}

async function submit() {
  if (loading.value) return;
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
.login {
  display: grid;
  grid-template-columns: minmax(0, 1.15fr) minmax(420px, 0.85fr);
  flex: 1;
  height: 100%;
  min-height: 0;
  overflow: hidden;
}

.brand-panel {
  position: relative;
  display: flex;
  flex-direction: column;
  justify-content: space-between;
  padding: 38px 52px 32px;
  overflow: hidden;
  color: rgba(226, 232, 240, 0.78);
  background:
    radial-gradient(720px 520px at 14% 0%, rgba(37, 99, 235, 0.28), transparent 64%),
    radial-gradient(560px 420px at 100% 100%, rgba(14, 116, 144, 0.16), transparent 62%),
    linear-gradient(155deg, #111c33 0%, #0f172a 62%, #0b1220 100%);
}

.brand-panel::before {
  content: "";
  position: absolute;
  inset: 0;
  pointer-events: none;
  background:
    repeating-linear-gradient(0deg,
      rgba(255, 255, 255, 0.026) 0 1px, transparent 1px 31px),
    repeating-linear-gradient(90deg,
      rgba(255, 255, 255, 0.018) 0 1px, transparent 1px 31px);
  mask-image: linear-gradient(180deg, rgba(0, 0, 0, 0.85), transparent 94%);
}

.brand-panel::after {
  content: "A";
  position: absolute;
  right: -40px;
  bottom: -150px;
  color: rgba(148, 197, 255, 0.045);
  font-family: var(--font-display);
  font-size: 620px;
  font-weight: 700;
  line-height: 1;
  pointer-events: none;
}

.brand-top {
  position: relative;
  z-index: 1;
  display: flex;
  align-items: center;
  gap: 12px;
}

.mark {
  width: 40px;
  height: 40px;
  display: flex;
  align-items: center;
  justify-content: center;
  gap: 2px;
  border: 1px solid rgba(255, 255, 255, 0.18);
  border-radius: 8px;
  background: rgba(59, 130, 246, 0.12);
  color: #f8fafc;
  font-family: var(--font-mono);
  font-size: 13px;
  font-weight: 600;
}

.mark i {
  color: #60a5fa;
  font-style: normal;
}

.brand-top > span {
  color: rgba(248, 250, 252, 0.75);
  font-family: var(--font-body);
  font-size: 15px;
  font-weight: 600;
  letter-spacing: 0.01em;
}

.brand-main {
  position: relative;
  z-index: 1;
  max-width: 640px;
  padding: 24px 0;
}

.kicker.light {
  color: rgba(147, 197, 253, 0.95);
}

.brand-main h1 {
  margin: 18px 0 0;
  color: #f8fafc;
  font-size: clamp(38px, 4.2vw, 60px);
  font-weight: 600;
  line-height: 1.08;
  letter-spacing: -0.025em;
}

.brand-main h1 em {
  color: #fbbf24;
  font-style: normal;
}

.brand-main h1 .brand-line {
  display: block;
}

/* 启动动效：标题两行从右滑入，其余元素依次淡入，整段不超过 1s。
   由 .is-animated 触发——主进程确认窗口已显示后才加上，避免动画在隐藏窗口里播完。 */
@keyframes brand-line-in {
  from {
    opacity: 0;
    transform: translateX(92px);
  }
  to {
    opacity: 1;
    transform: translateX(0);
  }
}

@keyframes brand-fade-in {
  from {
    opacity: 0;
    transform: translateY(10px);
  }
  to {
    opacity: 1;
    transform: translateY(0);
  }
}

/* 动效开始前只保留背景 */
.brand-main h1 .brand-line,
.brand-top,
.brand-main .kicker,
.brand-main .lead,
.capabilities li,
.brand-foot,
.form-card,
.form-foot {
  opacity: 0;
}

.login.is-animated .brand-main h1 .brand-line {
  animation: brand-line-in 420ms cubic-bezier(0.22, 0.61, 0.36, 1) both;
}

.login.is-animated .brand-main h1 .brand-line:nth-child(1) {
  animation-delay: 60ms;
}

.login.is-animated .brand-main h1 .brand-line:nth-child(2) {
  animation-delay: 150ms;
}

.login.is-animated .brand-top,
.login.is-animated .brand-main .kicker,
.login.is-animated .brand-main .lead,
.login.is-animated .capabilities li,
.login.is-animated .brand-foot,
.login.is-animated .form-card,
.login.is-animated .form-foot {
  animation: brand-fade-in 360ms ease-out both;
}

.login.is-animated .brand-top {
  animation-delay: 0ms;
}

.login.is-animated .brand-main .kicker {
  animation-delay: 180ms;
}

.login.is-animated .brand-main .lead {
  animation-delay: 300ms;
}

.login.is-animated .capabilities li:nth-child(1) {
  animation-delay: 360ms;
}

.login.is-animated .capabilities li:nth-child(2) {
  animation-delay: 410ms;
}

.login.is-animated .capabilities li:nth-child(3) {
  animation-delay: 460ms;
}

.login.is-animated .brand-foot {
  animation-delay: 480ms;
}

.login.is-animated .form-card {
  animation-delay: 220ms;
}

.login.is-animated .form-foot {
  animation-delay: 400ms;
}

@media (prefers-reduced-motion: reduce) {
  .brand-main h1 .brand-line,
  .brand-top,
  .brand-main .kicker,
  .brand-main .lead,
  .capabilities li,
  .brand-foot,
  .form-card,
  .form-foot {
    animation: none;
    opacity: 1;
  }
}

.lead {
  max-width: 480px;
  margin: 20px 0 0;
  color: rgba(203, 213, 225, 0.62);
  font-size: 13.5px;
  line-height: 1.85;
}

.capabilities {
  display: flex;
  flex-direction: column;
  gap: 0;
  max-width: 460px;
  margin: 36px 0 0;
  padding: 0;
  list-style: none;
  border-top: 1px solid rgba(255, 255, 255, 0.10);
}

.capabilities li {
  display: flex;
  align-items: center;
  gap: 16px;
  padding: 13px 2px;
  border-bottom: 1px solid rgba(255, 255, 255, 0.07);
}

.capabilities li > span {
  color: rgba(147, 197, 253, 0.8);
  font-family: var(--font-mono);
  font-size: 9.5px;
  letter-spacing: 0.12em;
}

.capabilities div {
  display: flex;
  align-items: baseline;
  gap: 14px;
}

.capabilities strong {
  min-width: 70px;
  color: rgba(248, 250, 252, 0.9);
  font-size: 13px;
  font-weight: 500;
}

.capabilities small {
  color: rgba(203, 213, 225, 0.45);
  font-size: 11.5px;
}

.brand-foot {
  position: relative;
  z-index: 1;
  display: flex;
  align-items: center;
  gap: 12px;
  color: rgba(203, 213, 225, 0.32);
  font-family: var(--font-mono);
  font-size: 9px;
  letter-spacing: 0.14em;
  text-transform: uppercase;
}

.brand-foot i {
  width: 28px;
  height: 1px;
  background: rgba(255, 255, 255, 0.18);
}

.form-panel {
  position: relative;
  display: flex;
  flex-direction: column;
  align-items: center;
  justify-content: center;
  gap: 18px;
  padding: 40px;
  background: var(--paper);
}

.form-panel::before {
  content: "";
  position: absolute;
  inset: 0;
  pointer-events: none;
  background:
    repeating-linear-gradient(0deg,
      rgba(15, 23, 42, 0.02) 0 1px, transparent 1px 32px),
    repeating-linear-gradient(90deg,
      rgba(15, 23, 42, 0.02) 0 1px, transparent 1px 32px);
}

.form-card {
  position: relative;
  z-index: 1;
  width: min(420px, 100%);
  padding: 34px 32px 28px;
  border: 1px solid var(--line);
  border-radius: 12px;
  background: var(--surface);
  box-shadow: var(--shadow);
}

.form-card::before {
  content: "";
  position: absolute;
  top: 0;
  left: 32px;
  right: 32px;
  height: 2px;
  border-radius: 2px;
  background: var(--accent);
}

.form-card h2 {
  margin: 10px 0 0;
  font-size: 28px;
  line-height: 1.15;
}

.hint {
  margin: 8px 0 24px;
  color: var(--muted);
  font-size: 12.5px;
}

.field-label {
  display: block;
  margin: 16px 0 7px;
  color: var(--text-soft);
  font-size: 11px;
  font-weight: 600;
  letter-spacing: 0.09em;
  text-transform: uppercase;
}

.submit {
  width: 100%;
  margin-top: 24px;
  height: 44px;
  font-size: 14px;
  letter-spacing: 0.04em;
}

.form-card .error-text {
  margin-top: 14px;
}

.accounts {
  margin-top: 26px;
  padding-top: 18px;
  border-top: 1px dashed var(--line-strong);
}

.accounts-label {
  display: block;
  margin-bottom: 10px;
  color: var(--muted);
  font-size: 10.5px;
  font-weight: 600;
  letter-spacing: 0.1em;
  text-transform: uppercase;
}

.account-row {
  display: grid;
  grid-template-columns: 1fr 1fr;
  gap: 8px;
}

.account-row button {
  display: flex;
  flex-direction: column;
  gap: 2px;
  padding: 9px 12px;
  border: 1px solid var(--line);
  border-radius: 6px;
  background: var(--surface);
  color: var(--text-soft);
  text-align: left;
  cursor: pointer;
  transition: border-color 160ms ease, background-color 160ms ease;
}

.account-row button:hover {
  border-color: rgba(30, 64, 175, 0.4);
  background: rgba(30, 64, 175, 0.05);
}

.account-row strong {
  font-family: var(--font-mono);
  font-size: 12px;
  font-weight: 500;
}

.account-row span {
  color: var(--muted);
  font-size: 10.5px;
}

.form-foot {
  position: relative;
  z-index: 1;
  margin: 0;
  color: var(--faint);
  font-family: var(--font-mono);
  font-size: 9.5px;
  letter-spacing: 0.1em;
}

@media (max-width: 1020px) {
  .login {
    grid-template-columns: 1fr;
    grid-template-rows: auto 1fr;
    height: auto;
    min-height: 100vh;
    overflow: auto;
  }

  .brand-panel {
    padding: 30px 32px 34px;
  }

  .brand-main {
    padding: 34px 0 8px;
  }

  .brand-main h1 {
    font-size: clamp(32px, 6vw, 46px);
  }

  .capabilities,
  .brand-foot {
    display: none;
  }

  .form-panel {
    padding: 34px 24px 48px;
  }
}

@media (max-width: 560px) {
  .brand-panel {
    padding: 24px 22px 28px;
  }

  .lead {
    display: none;
  }

  .form-card {
    padding: 30px 24px 26px;
  }

  .form-panel {
    padding: 24px 16px 40px;
  }
}
</style>
