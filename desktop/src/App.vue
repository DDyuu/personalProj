<template>
  <LoginView v-if="!session" @logged-in="onLoggedIn" />
  <div v-else class="shell">
    <aside class="rail">
      <div class="brand">
        <div class="brand-mark" aria-hidden="true">
          <span>E</span><i>/</i><span>A</span>
        </div>
        <div class="brand-copy">
          <strong>ERP Agent</strong>
          <span>采购业务控制台</span>
        </div>
      </div>

      <nav class="rail-nav" aria-label="主导航">
        <button v-for="item in tabs" :key="item.key" type="button"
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
        <div class="page-heading">
          <p class="kicker">{{ current.kicker }}</p>
          <h1>{{ current.label }}</h1>
          <p class="page-desc">{{ current.desc }}</p>
        </div>

        <div class="top-meta">
          <span class="meta-date">{{ today }}</span>
          <span class="meta-pill">{{ scopeLabel }}</span>
          <span class="meta-readonly"><i></i>Agent 只读</span>
        </div>

        <nav class="compact-nav" aria-label="主导航">
          <button v-for="item in tabs" :key="item.key" type="button"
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
            <ApView v-else :session="session" />
          </main>
          <AgentDock :session="session" @open-overlay="openOverlay" />
        </div>
      </div>
    </div>

    <!-- 重交互场景用全屏弹层承载，避免挤占中间业务区 -->
    <el-dialog v-model="overlayVisible" :title="overlayTitle" width="92%" top="4vh"
               destroy-on-close class="workspace-dialog">
      <EntryView v-if="overlayKey === 'entry'" :session="session" />
      <EntryChatView v-else-if="overlayKey === 'entry-chat'" :session="session" />
      <SupplierRiskView v-else-if="overlayKey === 'supplier-risk'" :session="session" />
    </el-dialog>
  </div>
</template>

<script setup>
import { computed, onMounted, ref } from 'vue';
import LoginView from './views/LoginView.vue';
import WorkbenchView from './views/WorkbenchView.vue';
import PurchaseOrderView from './views/PurchaseOrderView.vue';
import ReceiptView from './views/ReceiptView.vue';
import InventoryView from './views/InventoryView.vue';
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
    key: 'workbench', index: '01', label: '工作台', kicker: 'Overview',
    desc: '采购、收货、库存与应付的当期状态，以及需要今天处理的待办。',
    paths: ['M4 4h7v7H4z', 'M13 4h7v7h-7z', 'M4 13h7v7H4z', 'M13 13h7v7h-7z']
  },
  {
    key: 'purchase', index: '02', label: '采购订单', kicker: 'Purchase order',
    desc: '新建、审批采购单，并从这里生成收货单草稿。',
    paths: ['M5 4h14v16H5z', 'M9 8h6', 'M9 12h6', 'M9 16h4']
  },
  {
    key: 'receipt', index: '03', label: '收货管理', kicker: 'Goods receipt',
    desc: '草稿收货单过账后才会计入库存与采购已收数量。',
    paths: ['M12 3v11', 'M8 10l4 4 4-4', 'M4 17v3h16v-3']
  },
  {
    key: 'inventory', index: '04', label: '库存查询', kicker: 'Inventory',
    desc: '批次库龄与金额，以及每一次出入库的来源单据。',
    paths: ['M4 7l8-4 8 4-8 4-8-4z', 'M4 12l8 4 8-4', 'M4 17l8 4 8-4']
  },
  {
    key: 'ap', index: '05', label: '应付发票', kicker: 'AP reconciliation',
    desc: '发票三单匹配、差异放行与暂估计提，阈值由确定性代码判定。',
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

const current = computed(() => tabs.find((item) => item.key === bizNav.tab) || tabs[0]);
const overlayTitle = computed(() => OVERLAY_TITLES[overlayKey.value] || '');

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

onMounted(initBackend);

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
</script>

<style scoped>
.shell {
  display: flex;
  height: 100vh;
  min-width: 0;
}

.rail {
  position: relative;
  width: 236px;
  flex: 0 0 236px;
  display: flex;
  flex-direction: column;
  padding: 24px 14px 16px;
  color: rgba(255, 250, 242, 0.78);
  background:
    radial-gradient(420px 280px at 18% 0%, rgba(177, 90, 42, 0.26), transparent 68%),
    linear-gradient(180deg, #1d211b 0%, #141712 100%);
  overflow: hidden;
}

.rail::before {
  content: "";
  position: absolute;
  inset: 0;
  pointer-events: none;
  background: repeating-linear-gradient(
    0deg,
    rgba(255, 255, 255, 0.028) 0 1px,
    transparent 1px 29px
  );
  mask-image: linear-gradient(180deg, rgba(0, 0, 0, 0.7), transparent 92%);
}

.brand {
  position: relative;
  display: flex;
  align-items: center;
  gap: 12px;
  padding: 0 10px 22px;
  border-bottom: 1px solid rgba(255, 255, 255, 0.09);
}

.brand-mark {
  width: 40px;
  height: 40px;
  flex: 0 0 40px;
  display: flex;
  align-items: center;
  justify-content: center;
  gap: 2px;
  border: 1px solid rgba(255, 250, 242, 0.22);
  border-radius: 10px;
  background: rgba(255, 250, 242, 0.04);
  color: #fdf7ec;
  font-family: var(--font-display);
  font-size: 15px;
  font-weight: 600;
  letter-spacing: 0.02em;
}

.brand-mark i {
  font-style: normal;
  color: var(--accent);
}

.brand-copy {
  display: flex;
  flex-direction: column;
  gap: 3px;
  min-width: 0;
}

.brand-copy strong {
  color: #f8f3e8;
  font-family: var(--font-display);
  font-size: 15px;
  font-weight: 600;
  letter-spacing: 0.01em;
}

.brand-copy span {
  color: rgba(255, 250, 242, 0.44);
  font-family: var(--font-mono);
  font-size: 9.5px;
  letter-spacing: 0.14em;
  text-transform: uppercase;
}

.rail-nav {
  position: relative;
  display: flex;
  flex-direction: column;
  gap: 4px;
  padding-top: 18px;
}

.nav-item {
  display: grid;
  grid-template-columns: 20px 1fr auto;
  align-items: center;
  gap: 11px;
  width: 100%;
  padding: 10px 12px;
  border: 1px solid transparent;
  border-radius: 10px;
  background: transparent;
  color: rgba(255, 250, 242, 0.62);
  font-family: var(--font-body);
  font-size: 13.5px;
  text-align: left;
  cursor: pointer;
  transition: background-color 160ms ease, color 160ms ease,
              border-color 160ms ease;
}

.nav-item:hover {
  background: rgba(255, 250, 242, 0.055);
  color: rgba(255, 250, 242, 0.92);
}

.nav-item.active {
  border-color: rgba(177, 90, 42, 0.34);
  background: linear-gradient(90deg,
    rgba(177, 90, 42, 0.28), rgba(177, 90, 42, 0.06));
  color: #fff8ee;
  box-shadow: inset 2px 0 0 var(--accent);
}

.nav-icon {
  display: grid;
  place-items: center;
  color: currentColor;
}

.nav-icon svg {
  width: 18px;
  height: 18px;
}

.nav-item.active .nav-icon {
  color: #e9a273;
}

.nav-label {
  font-weight: 500;
  letter-spacing: 0.01em;
}

.nav-index {
  font-family: var(--font-mono);
  font-size: 9.5px;
  letter-spacing: 0.1em;
  color: rgba(255, 250, 242, 0.26);
}

.nav-item.active .nav-index {
  color: rgba(233, 162, 115, 0.8);
}

.rail-foot {
  position: relative;
  margin-top: auto;
  display: flex;
  align-items: center;
  gap: 8px;
  padding: 16px 8px 4px;
  border-top: 1px solid rgba(255, 255, 255, 0.09);
}

.rail-user {
  display: flex;
  align-items: center;
  gap: 10px;
  min-width: 0;
}

.avatar {
  width: 36px;
  height: 36px;
  flex: 0 0 36px;
  display: grid;
  place-items: center;
  border-radius: 50%;
  background: var(--accent-soft);
  color: var(--accent-deep);
  font-family: var(--font-display);
  font-size: 15px;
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
  color: #f5efe4;
  font-size: 12.5px;
  font-weight: 500;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.rail-user-copy small {
  overflow: hidden;
  color: rgba(255, 250, 242, 0.42);
  font-size: 10.5px;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.logout {
  margin-left: auto;
  padding: 5px 10px;
  border: 1px solid rgba(255, 250, 242, 0.14);
  border-radius: 999px;
  background: transparent;
  color: rgba(255, 250, 242, 0.55);
  font-family: var(--font-body);
  font-size: 11px;
  cursor: pointer;
  transition: border-color 160ms ease, color 160ms ease;
}

.logout:hover {
  border-color: rgba(233, 162, 115, 0.6);
  color: #f4c6a5;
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
  align-items: flex-end;
  justify-content: space-between;
  gap: 24px;
  padding: 26px 34px 18px;
  border-bottom: 1px solid var(--line);
  background: rgba(241, 237, 228, 0.62);
  backdrop-filter: blur(10px);
  position: relative;
  z-index: 2;
}

.page-heading {
  min-width: 0;
}

.page-heading h1 {
  margin: 5px 0 0;
  font-size: 32px;
  line-height: 1.04;
}

.page-desc {
  max-width: 680px;
  margin: 8px 0 0;
  color: var(--muted);
  font-size: 12.5px;
  line-height: 1.6;
}

.top-meta {
  display: flex;
  align-items: center;
  justify-content: flex-end;
  flex-wrap: wrap;
  gap: 8px;
  padding-bottom: 4px;
}

.meta-date {
  color: var(--muted);
  font-size: 11px;
  letter-spacing: 0.08em;
}

.meta-pill {
  padding: 5px 10px;
  border: 1px solid var(--line);
  border-radius: 999px;
  background: rgba(255, 253, 248, 0.6);
  color: var(--text-soft);
  font-size: 11.5px;
}

.meta-readonly {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  padding: 5px 10px;
  border: 1px solid rgba(63, 107, 79, 0.24);
  border-radius: 999px;
  background: rgba(63, 107, 79, 0.08);
  color: var(--success);
  font-size: 11.5px;
}

.meta-readonly i {
  width: 6px;
  height: 6px;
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
    width: 88px;
    flex-basis: 88px;
    padding: 22px 10px 14px;
  }

  .brand {
    justify-content: center;
    padding: 0 0 20px;
  }

  .brand-copy {
    display: none;
  }

  .nav-item {
    grid-template-columns: 1fr;
    justify-items: center;
    gap: 0;
    padding: 12px 8px;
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
    padding: 22px 24px 16px;
  }

  .page-heading h1 {
    font-size: 28px;
  }
}

@media (max-width: 860px) {
  .rail {
    display: none;
  }

  .topbar {
    flex-wrap: wrap;
    align-items: flex-start;
    padding: 20px 20px 12px;
  }

  .page-desc {
    display: none;
  }

  .top-meta {
    justify-content: flex-start;
    padding-bottom: 0;
  }

  .compact-nav {
    display: flex;
    gap: 6px;
    width: 100%;
    padding-top: 12px;
    overflow-x: auto;
  }

  .compact-nav button {
    flex: 0 0 auto;
    padding: 6px 11px;
    border: 1px solid var(--line);
    border-radius: 999px;
    background: rgba(255, 253, 248, 0.55);
    color: var(--text-soft);
    font-family: var(--font-body);
    font-size: 12px;
    cursor: pointer;
  }

  .compact-nav button.active {
    border-color: var(--accent);
    background: var(--accent);
    color: #fffaf1;
  }
}

@media (max-width: 560px) {
  .page-heading h1 {
    font-size: 24px;
  }

  .meta-date,
  .meta-pill {
    display: none;
  }
}
</style>
