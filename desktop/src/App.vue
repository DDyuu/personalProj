<template>
  <div class="app-root">
    <!-- Electron 无边框窗口：自绘标题栏；浏览器模式自动隐藏 -->
    <header v-if="isElectron" class="window-bar">
      <div class="window-brand">
        <span class="window-mark" aria-hidden="true">E<i>/</i>A</span>
        <span class="window-title">ERP Agent</span>
        <span class="window-sub">采购业务控制台</span>
      </div>
      <div class="window-drag" aria-hidden="true"></div>
      <div class="window-controls">
        <button type="button" aria-label="最小化" title="最小化"
                @click="windowAction('minimize')">
          <svg viewBox="0 0 12 12" aria-hidden="true"><path d="M3 6h6" /></svg>
        </button>
        <button type="button" :aria-label="maximized ? '还原' : '最大化'"
                :title="maximized ? '还原' : '最大化'"
                @click="windowAction('toggle')">
          <svg v-if="!maximized" viewBox="0 0 12 12" aria-hidden="true">
            <rect x="3.2" y="3.2" width="5.6" height="5.6" />
          </svg>
          <svg v-else viewBox="0 0 12 12" aria-hidden="true">
            <rect x="2.6" y="4.4" width="5" height="5" />
            <path d="M4.6 4.4V2.6h4.8v4.8H7.6" />
          </svg>
        </button>
        <button type="button" class="window-close" aria-label="关闭" title="关闭"
                @click="windowAction('close')">
          <svg viewBox="0 0 12 12" aria-hidden="true">
            <path d="M3.4 3.4l5.2 5.2M8.6 3.4L3.4 8.6" />
          </svg>
        </button>
      </div>
    </header>

    <LoginView v-if="!session" @logged-in="onLoggedIn" />

    <div v-else class="shell">
      <aside class="rail">
        <div class="brand">
          <div class="brand-mark" aria-hidden="true">
            <span>E</span><i>/</i><span>A</span>
          </div>
          <div class="brand-copy">
            <strong>ERP Agent</strong>
            <span>Procurement console</span>
          </div>
        </div>

        <nav class="rail-nav" aria-label="主导航">
          <button v-for="item in navTabs" :key="item.key" type="button"
                  class="nav-item" :class="{ active: bizNav.tab === item.key }"
                  :aria-current="bizNav.tab === item.key ? 'page' : undefined"
                  @click="bizNav.tab = item.key">
            <span class="nav-icon" aria-hidden="true">
              <svg viewBox="0 0 24 24" fill="none" stroke="currentColor"
                   stroke-width="1.6" stroke-linecap="round" stroke-linejoin="round">
                <path v-for="(d, i) in item.paths" :key="i" :d="d" />
              </svg>
            </span>
            <span class="nav-label">{{ item.label }}</span>
            <span class="nav-index">{{ item.index }}</span>
          </button>
        </nav>

        <div class="rail-foot">
          <div class="rail-user">
            <span class="avatar">{{ initials }}</span>
            <span class="rail-user-copy">
              <strong>{{ session.nickName }}</strong>
              <small>{{ scopeLabel }}</small>
            </span>
          </div>
          <button type="button" class="logout" @click="onLogout">退出</button>
        </div>
      </aside>

      <div class="workspace">
        <header class="topbar">
          <div class="top-context">
            <span class="top-context-kicker">{{ activeTab.index }} / Workspace</span>
            <strong>{{ activeTab.label }}</strong>
          </div>

          <div class="top-meta">
            <span class="meta-date">{{ today }}</span>
            <span class="meta-pill">{{ scopeLabel }}</span>
            <span class="meta-readonly"><i></i>Agent 只读</span>
          </div>

          <nav class="compact-nav" aria-label="主导航">
            <button v-for="item in navTabs" :key="item.key" type="button"
                    :class="{ active: bizNav.tab === item.key }"
                    @click="bizNav.tab = item.key">{{ item.label }}</button>
          </nav>
        </header>

        <div class="stage">
          <div class="biz-split">
            <main class="biz-main">
              <WorkbenchView v-if="bizNav.tab === 'workbench'" :session="session"
                             @open-overlay="openOverlay" />
              <PurchaseOrderView v-else-if="bizNav.tab === 'purchase'" :session="session" />
              <ReceiptView v-else-if="bizNav.tab === 'receipt'" :session="session" />
              <InventoryView v-else-if="bizNav.tab === 'inventory'" :session="session" />
              <AdminView v-else-if="bizNav.tab === 'admin'" :session="session" />
              <ApView v-else :session="session" />
            </main>
            <AgentDock :session="session" @open-overlay="openOverlay" />
          </div>
        </div>
      </div>

      <!-- 重交互场景用全屏弹层承载，避免挤占中间业务区 -->
      <el-dialog v-model="overlayVisible" :title="overlayTitle" width="92%" top="4vh"
                 append-to-body destroy-on-close class="workspace-dialog">
        <EntryView v-if="overlayKey === 'entry'" :session="session" />
        <EntryChatView v-else-if="overlayKey === 'entry-chat'" :session="session" />
        <SupplierRiskView v-else-if="overlayKey === 'supplier-risk'" :session="session" />
      </el-dialog>
    </div>
  </div>
</template>

<script setup>
import { computed, onMounted, onUnmounted, ref } from 'vue';
import LoginView from './views/LoginView.vue';
import WorkbenchView from './views/WorkbenchView.vue';
import PurchaseOrderView from './views/PurchaseOrderView.vue';
import ReceiptView from './views/ReceiptView.vue';
import InventoryView from './views/InventoryView.vue';
import AdminView from './views/AdminView.vue';
import ApView from './views/ApView.vue';
import EntryView from './views/EntryView.vue';
import EntryChatView from './views/EntryChatView.vue';
import SupplierRiskView from './views/SupplierRiskView.vue';
import AgentDock from './components/AgentDock.vue';
import { bizNav } from './workbenchState';
import { initBackend } from './api';

// 左栏只保留五个业务入口
const tabs = [
  {
    key: 'workbench', index: '01', label: '工作台',
    paths: ['M4 4h7v7H4z', 'M13 4h7v7h-7z', 'M4 13h7v7H4z', 'M13 13h7v7h-7z']
  },
  {
    key: 'purchase', index: '02', label: '采购订单',
    paths: ['M5 4h14v16H5z', 'M9 8h6', 'M9 12h6', 'M9 16h4']
  },
  {
    key: 'receipt', index: '03', label: '收货管理',
    paths: ['M12 3v11', 'M8 10l4 4 4-4', 'M4 17v3h16v-3']
  },
  {
    key: 'inventory', index: '04', label: '库存查询',
    paths: ['M4 7l8-4 8 4-8 4-8-4z', 'M4 12l8 4 8-4', 'M4 17l8 4 8-4']
  },
  {
    key: 'ap', index: '05', label: '应付发票',
    paths: ['M6 3h9l3 3v15H6z', 'M9 9h6', 'M9 13h6', 'M9 17h4']
  }
];

// 弹层承载的重交互场景
const OVERLAY_TITLES = {
  entry: '单据录入',
  'entry-chat': '对话录入',
  'supplier-risk': '供应商风险'
};

const session = ref(null);
const overlayVisible = ref(false);
const overlayKey = ref('');
const maximized = ref(false);
const isElectron = Boolean(window.erpBridge?.isElectron);

// 管理中心仅对 admin 可见；普通采购员不展示入口
const ADMIN_TAB = {
  key: 'admin', index: '06', label: '管理中心',
  paths: ['M12 3l7 3v5c0 4.5-3 7.5-7 9-4-1.5-7-4.5-7-9V6l7-3z', 'M9 12l2 2 4-4']
};

const overlayTitle = computed(() => OVERLAY_TITLES[overlayKey.value] || '');
const navTabs = computed(() => (
  Array.isArray(session.value?.roles) && session.value.roles.includes('admin')
    ? [...tabs, ADMIN_TAB]
    : tabs
));
const activeTab = computed(
  () => navTabs.value.find((item) => item.key === bizNav.tab) || navTabs.value[0]
);

const scopeLabel = computed(() => {
  const value = session.value;
  if (!value) return '';
  if (value.dataScope === 'all') return '全部数据权限';
  const ids = (value.deptIds || []).join(' · ');
  return ids ? `部门 ${ids}` : '未分配部门';
});

const initials = computed(() => {
  const name = session.value?.nickName || session.value?.userName || '?';
  return String(name).slice(0, 1).toUpperCase();
});

const today = computed(() => {
  const value = new Intl.DateTimeFormat('zh-CN', {
    year: 'numeric', month: '2-digit', day: '2-digit'
  }).format(new Date());
  return value.replace(/\//g, '.');
});

let stopMaximizeListener = null;

onMounted(() => {
  initBackend();
  if (window.erpWindow?.onMaximizeChange) {
    stopMaximizeListener = window.erpWindow.onMaximizeChange((value) => {
      maximized.value = Boolean(value);
    });
  }
});

onUnmounted(() => {
  if (stopMaximizeListener) stopMaximizeListener();
});

function onLoggedIn(value) {
  session.value = value;
  bizNav.tab = 'workbench';
}

function onLogout() {
  session.value = null;
  bizNav.tab = 'workbench';
}

function openOverlay(key) {
  overlayKey.value = key;
  overlayVisible.value = true;
}

function windowAction(action) {
  const api = window.erpWindow;
  if (!api) return;
  if (action === 'minimize') api.minimize();
  else if (action === 'toggle') api.toggleMaximize();
  else if (action === 'close') api.close();
}
</script>

<style scoped>
.app-root {
  display: flex;
  flex-direction: column;
  height: 100vh;
  min-width: 0;
  overflow: hidden;
}

/* --------------------------------------------------------------------------
   Electron 自绘标题栏
   -------------------------------------------------------------------------- */

.window-bar {
  display: flex;
  align-items: center;
  flex: 0 0 38px;
  height: 38px;
  padding-left: 14px;
  background: var(--ink-900);
  color: #cbd5e1;
  user-select: none;
}

.window-brand {
  display: flex;
  align-items: center;
  gap: 9px;
  flex: 0 0 auto;
  -webkit-app-region: drag;
}

.window-mark {
  display: inline-flex;
  align-items: center;
  gap: 1px;
  padding: 2px 5px;
  border: 1px solid rgba(255, 255, 255, 0.16);
  border-radius: 4px;
  color: #f8fafc;
  font-family: var(--font-mono);
  font-size: 9px;
  font-weight: 600;
  line-height: 1;
}

.window-mark i {
  color: #60a5fa;
  font-style: normal;
}

.window-title {
  color: #f8fafc;
  font-size: 11.5px;
  font-weight: 600;
  letter-spacing: 0.01em;
}

.window-sub {
  padding-left: 9px;
  border-left: 1px solid rgba(255, 255, 255, 0.14);
  color: rgba(203, 213, 225, 0.55);
  font-family: var(--font-mono);
  font-size: 9px;
  letter-spacing: 0.08em;
  text-transform: uppercase;
}

.window-drag {
  flex: 1;
  height: 100%;
  -webkit-app-region: drag;
}

.window-controls {
  display: flex;
  align-items: stretch;
  height: 100%;
  -webkit-app-region: no-drag;
}

.window-controls button {
  display: grid;
  place-items: center;
  width: 46px;
  height: 100%;
  padding: 0;
  border: 0;
  background: transparent;
  color: #cbd5e1;
  cursor: pointer;
  transition: background-color 140ms ease, color 140ms ease;
}

.window-controls button:hover {
  background: rgba(255, 255, 255, 0.09);
  color: #ffffff;
}

.window-controls .window-close:hover {
  background: #dc2626;
}

.window-controls svg {
  width: 12px;
  height: 12px;
  fill: none;
  stroke: currentColor;
  stroke-width: 1.2;
}

.window-controls svg rect {
  fill: none;
}

/* --------------------------------------------------------------------------
   应用外壳
   -------------------------------------------------------------------------- */

.shell {
  display: flex;
  flex: 1;
  min-height: 0;
  min-width: 0;
}

.rail {
  position: relative;
  width: 232px;
  flex: 0 0 232px;
  display: flex;
  flex-direction: column;
  padding: 20px 12px 14px;
  color: rgba(226, 232, 240, 0.66);
  background: var(--ink-900);
  border-right: 1px solid rgba(255, 255, 255, 0.06);
  overflow: hidden;
}

.rail::before {
  content: "";
  position: absolute;
  inset: 0;
  pointer-events: none;
  background:
    linear-gradient(180deg, rgba(59, 130, 246, 0.10), transparent 34%),
    repeating-linear-gradient(0deg,
      rgba(255, 255, 255, 0.018) 0 1px, transparent 1px 30px);
  mask-image: linear-gradient(180deg, rgba(0, 0, 0, 0.75), transparent 94%);
}

.brand {
  position: relative;
  display: flex;
  align-items: center;
  gap: 11px;
  padding: 0 8px 18px;
  border-bottom: 1px solid rgba(255, 255, 255, 0.08);
}

.brand-mark {
  width: 36px;
  height: 36px;
  flex: 0 0 36px;
  display: flex;
  align-items: center;
  justify-content: center;
  gap: 1px;
  border: 1px solid rgba(255, 255, 255, 0.16);
  border-radius: 8px;
  background: rgba(59, 130, 246, 0.10);
  color: #f8fafc;
  font-family: var(--font-mono);
  font-size: 12px;
  font-weight: 600;
}

.brand-mark i {
  font-style: normal;
  color: #60a5fa;
}

.brand-copy {
  display: flex;
  flex-direction: column;
  gap: 3px;
  min-width: 0;
}

.brand-copy strong {
  color: #f8fafc;
  font-family: var(--font-body);
  font-size: 13.5px;
  font-weight: 600;
  letter-spacing: 0.01em;
}

.brand-copy span {
  color: rgba(203, 213, 225, 0.45);
  font-family: var(--font-mono);
  font-size: 8.5px;
  letter-spacing: 0.12em;
  text-transform: uppercase;
}

.rail-nav {
  position: relative;
  display: flex;
  flex-direction: column;
  gap: 3px;
  padding-top: 16px;
}

.nav-item {
  display: grid;
  grid-template-columns: 18px 1fr auto;
  align-items: center;
  gap: 10px;
  width: 100%;
  padding: 9px 10px;
  border: 1px solid transparent;
  border-radius: 6px;
  background: transparent;
  color: rgba(226, 232, 240, 0.62);
  font-family: var(--font-body);
  font-size: 13px;
  text-align: left;
  cursor: pointer;
  transition: background-color 160ms ease, color 160ms ease,
              box-shadow 160ms ease;
}

.nav-item:hover {
  background: rgba(255, 255, 255, 0.055);
  color: rgba(248, 250, 252, 0.95);
}

.nav-item.active {
  background: rgba(59, 130, 246, 0.15);
  color: #ffffff;
  box-shadow: inset 2px 0 0 #3b82f6;
}

.nav-icon {
  display: grid;
  place-items: center;
  color: currentColor;
}

.nav-icon svg {
  width: 17px;
  height: 17px;
}

.nav-item.active .nav-icon {
  color: #93c5fd;
}

.nav-label {
  font-weight: 500;
  letter-spacing: 0.01em;
}

.nav-index {
  color: rgba(203, 213, 225, 0.28);
  font-family: var(--font-mono);
  font-size: 9px;
  letter-spacing: 0.08em;
}

.nav-item.active .nav-index {
  color: rgba(147, 197, 253, 0.85);
}

.rail-foot {
  position: relative;
  margin-top: auto;
  display: flex;
  align-items: center;
  gap: 8px;
  padding: 14px 6px 2px;
  border-top: 1px solid rgba(255, 255, 255, 0.08);
}

.rail-user {
  display: flex;
  align-items: center;
  gap: 9px;
  min-width: 0;
}

.avatar {
  width: 32px;
  height: 32px;
  flex: 0 0 32px;
  display: grid;
  place-items: center;
  border-radius: 6px;
  background: rgba(59, 130, 246, 0.18);
  color: #bfdbfe;
  font-family: var(--font-body);
  font-size: 13px;
  font-weight: 600;
}

.rail-user-copy {
  display: flex;
  flex-direction: column;
  gap: 2px;
  min-width: 0;
}

.rail-user-copy strong {
  overflow: hidden;
  color: #e2e8f0;
  font-size: 12px;
  font-weight: 500;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.rail-user-copy small {
  overflow: hidden;
  color: rgba(203, 213, 225, 0.45);
  font-size: 10px;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.logout {
  margin-left: auto;
  padding: 5px 9px;
  border: 1px solid rgba(255, 255, 255, 0.14);
  border-radius: 5px;
  background: transparent;
  color: rgba(203, 213, 225, 0.6);
  font-family: var(--font-body);
  font-size: 10.5px;
  cursor: pointer;
  transition: border-color 160ms ease, color 160ms ease,
              background-color 160ms ease;
}

.logout:hover {
  border-color: rgba(248, 113, 113, 0.55);
  background: rgba(220, 38, 38, 0.12);
  color: #fecaca;
}

.workspace {
  flex: 1;
  min-width: 0;
  display: flex;
  flex-direction: column;
  background: transparent;
}

.topbar {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 16px;
  flex: 0 0 54px;
  height: 54px;
  padding: 0 24px;
  border-bottom: 1px solid var(--line);
  background: rgba(255, 255, 255, 0.86);
  backdrop-filter: blur(8px);
  position: relative;
  z-index: 2;
}

.top-context {
  display: flex;
  flex-direction: column;
  gap: 2px;
  min-width: 0;
}

.top-context-kicker {
  color: var(--accent);
  font-family: var(--font-mono);
  font-size: 8.5px;
  letter-spacing: 0.14em;
  text-transform: uppercase;
}

.top-context strong {
  color: var(--text);
  font-size: 13px;
  font-weight: 600;
  letter-spacing: 0.01em;
}

.top-meta {
  display: flex;
  align-items: center;
  justify-content: flex-end;
  flex-wrap: wrap;
  gap: 8px;
}

.meta-date {
  color: var(--muted);
  font-family: var(--font-mono);
  font-size: 10.5px;
  letter-spacing: 0.04em;
}

.meta-pill {
  padding: 4px 9px;
  border: 1px solid var(--line);
  border-radius: 5px;
  background: var(--surface);
  color: var(--text-soft);
  font-size: 11px;
}

.meta-readonly {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  padding: 4px 9px;
  border: 1px solid rgba(21, 128, 61, 0.24);
  border-radius: 5px;
  background: rgba(21, 128, 61, 0.06);
  color: var(--success);
  font-size: 11px;
}

.meta-readonly i {
  width: 5px;
  height: 5px;
  border-radius: 50%;
  background: var(--success);
  animation: soft-pulse 2.6s ease-in-out infinite;
}

.compact-nav {
  display: none;
}

.stage {
  flex: 1;
  min-height: 0;
  position: relative;
  overflow: hidden;
}

@media (max-width: 1180px) {
  .rail {
    width: 76px;
    flex-basis: 76px;
    padding: 18px 8px 12px;
  }

  .brand {
    justify-content: center;
    padding: 0 0 16px;
  }

  .brand-copy {
    display: none;
  }

  .nav-item {
    grid-template-columns: 1fr;
    justify-items: center;
    gap: 0;
    padding: 11px 6px;
  }

  .nav-label,
  .nav-index,
  .rail-user-copy,
  .logout {
    display: none;
  }

  .rail-foot {
    justify-content: center;
  }

  .topbar {
    padding: 0 18px;
  }
}

@media (max-width: 860px) {
  .rail {
    display: none;
  }

  .topbar {
    flex-wrap: wrap;
    align-items: center;
    height: auto;
    min-height: 54px;
    padding: 10px 16px;
  }

  .top-context {
    display: none;
  }

  .top-meta {
    justify-content: flex-start;
  }

  .compact-nav {
    display: flex;
    gap: 6px;
    width: 100%;
    padding-top: 8px;
    overflow-x: auto;
  }

  .compact-nav button {
    flex: 0 0 auto;
    padding: 5px 10px;
    border: 1px solid var(--line);
    border-radius: 5px;
    background: var(--surface);
    color: var(--text-soft);
    font-family: var(--font-body);
    font-size: 12px;
    cursor: pointer;
  }

  .compact-nav button.active {
    border-color: var(--accent);
    background: var(--accent);
    color: #ffffff;
  }
}

@media (max-width: 560px) {
  .meta-date,
  .meta-pill,
  .window-sub {
    display: none;
  }
}
</style>
