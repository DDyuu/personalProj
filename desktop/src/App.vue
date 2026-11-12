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
          <span>采购智能控制台</span>
        </div>
      </div>

      <nav class="rail-nav" aria-label="主导航">
        <button v-for="item in tabs" :key="item.key" type="button"
                class="nav-item" :class="{ active: tab === item.key }"
                :aria-current="tab === item.key ? 'page' : undefined"
                @click="tab = item.key">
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
          <span class="meta-readonly"><i></i>只读智能层</span>
        </div>

        <nav class="compact-nav" aria-label="主导航">
          <button v-for="item in tabs" :key="item.key" type="button"
                  :class="{ active: tab === item.key }"
                  @click="tab = item.key">{{ item.label }}</button>
        </nav>
      </header>

      <main class="stage">
        <ChatView v-show="tab === 'chat'" :session="session" />
        <AssistantView v-if="tab === 'assistant'" :session="session" />
        <EntryView v-if="tab === 'entry'" :session="session" />
        <EntryChatView v-if="tab === 'entry-chat'" :session="session" />
        <TrackView v-if="tab === 'track'" :session="session" />
        <ApView v-if="tab === 'ap'" :session="session" />
        <SupplierRiskView v-if="tab === 'supplier-risk'" :session="session" />
      </main>
    </div>
  </div>
</template>

<script setup>
import { computed, onMounted, ref } from 'vue';
import LoginView from './views/LoginView.vue';
import ChatView from './views/ChatView.vue';
import AssistantView from './views/AssistantView.vue';
import EntryView from './views/EntryView.vue';
import EntryChatView from './views/EntryChatView.vue';
import TrackView from './views/TrackView.vue';
import ApView from './views/ApView.vue';
import SupplierRiskView from './views/SupplierRiskView.vue';
import { initBackend } from './api';

const tabs = [
  {
    key: 'chat',
    index: '01',
    label: '智能问数',
    kicker: 'Semantic query',
    desc: '用业务语言直接提问，语义层负责翻译成受控查询并附带口径。',
    paths: ['M4 5.5h16V16H9l-5 4V5.5z']
  },
  {
    key: 'assistant',
    index: '02',
    label: '采购助手',
    kicker: 'Procurement copilot',
    desc: '多步工具调用与制度引用，只读回答采购与库存问题。',
    paths: [
      'M12 3l1.9 5.1L19 10l-5.1 1.9L12 17l-1.9-5.1L5 10l5.1-1.9L12 3z',
      'M19 16l.7 2.3L22 19l-2.3.7L19 22l-.7-2.3L16 19l2.3-.7L19 16z'
    ]
  },
  {
    key: 'entry',
    index: '03',
    label: '单据录入',
    kicker: 'Document intake',
    desc: '抽取送货单 → 人工核对 → 生成入库草稿，写操作始终由人确认。',
    paths: ['M12 3v11', 'M8 10l4 4 4-4', 'M4 17v3h16v-3']
  },
  {
    key: 'entry-chat',
    index: '04',
    label: '对话录入',
    kicker: 'Conversational entry',
    desc: '逐项追问缺失或歧义字段，信息补全后再生成待确认草稿。',
    paths: [
      'M3 5h11v7H7l-4 3V5z',
      'M9 12h12v7h-3l-3 2v-2H9v-7z'
    ]
  },
  {
    key: 'track',
    index: '05',
    label: '业务追踪',
    kicker: 'Order tracing',
    desc: '沿采购单、收货单与物料链路定位卡点，给出下一步动作。',
    paths: [
      'M5 4h6v6H5z',
      'M13 14h6v6h-6z',
      'M11 7h3a2 2 0 012 2v5'
    ]
  },
  {
    key: 'ap',
    index: '06',
    label: '应付匹配',
    kicker: 'AP reconciliation',
    desc: '发票三单匹配、差异放行与暂估计提，阈值由确定性代码判定。',
    paths: [
      'M6 3h9l3 3v15H6z',
      'M9 9h6',
      'M9 13h6',
      'M9 17h4'
    ]
  },
  {
    key: 'supplier-risk',
    index: '07',
    label: '供应商风险',
    kicker: 'Supplier risk',
    desc: '交期、收货价差与发票差异的横向复核，报告只给建议。',
    paths: [
      'M12 3l7 3v5.5c0 4.2-2.9 7.4-7 9.5-4.1-2.1-7-5.3-7-9.5V6l7-3z',
      'M12 8v5',
      'M12 16.5h.01'
    ]
  }
];

const session = ref(null);
const tab = ref('chat');

const current = computed(() => tabs.find((item) => item.key === tab.value) || tabs[0]);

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
  tab.value = 'chat';
}

function onLogout() {
  session.value = null;
  tab.value = 'chat';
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
