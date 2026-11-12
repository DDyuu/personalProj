<template>
  <LoginView v-if="!session" @logged-in="onLoggedIn" />
  <div v-else class="shell">
    <header class="bar">
      <div class="left">
        <span class="who">{{ who }}</span>
        <el-button size="small" :type="tab === 'chat' ? 'primary' : ''"
                   @click="tab = 'chat'">智能问数</el-button>
        <el-button size="small" :type="tab === 'assistant' ? 'primary' : ''"
                   @click="tab = 'assistant'">采购助手</el-button>
        <el-button size="small" :type="tab === 'entry' ? 'primary' : ''"
                   @click="tab = 'entry'">单据录入</el-button>
        <el-button size="small" :type="tab === 'entry-chat' ? 'primary' : ''"
                   @click="tab = 'entry-chat'">对话录入</el-button>
        <el-button size="small" :type="tab === 'track' ? 'primary' : ''"
                   @click="tab = 'track'">业务追踪</el-button>
        <el-button size="small" :type="tab === 'ap' ? 'primary' : ''"
                   @click="tab = 'ap'">应付匹配</el-button>
        <el-button size="small" :type="tab === 'supplier-risk' ? 'primary' : ''"
                   @click="tab = 'supplier-risk'">供应商风险</el-button>
      </div>
      <el-button size="small" @click="onLogout">退出</el-button>
    </header>
    <div class="view">
      <ChatView v-show="tab === 'chat'" :session="session" />
      <AssistantView v-if="tab === 'assistant'" :session="session" />
      <EntryView v-if="tab === 'entry'" :session="session" />
      <EntryChatView v-if="tab === 'entry-chat'" :session="session" />
      <TrackView v-if="tab === 'track'" :session="session" />
      <ApView v-if="tab === 'ap'" :session="session" />
      <SupplierRiskView v-if="tab === 'supplier-risk'" :session="session" />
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

const session = ref(null);
const tab = ref('chat');

const who = computed(() => {
  const s = session.value;
  if (!s) return '';
  const scope = s.dataScope === 'all' ? '全部数据权限' : `部门 ${(s.deptIds || []).join(',')}`;
  return `${s.nickName} · ${scope}`;
});

onMounted(initBackend);

function onLoggedIn(value) {
  session.value = value;
}

function onLogout() {
  session.value = null;
  tab.value = 'chat';
}
</script>

<style scoped>
.shell { display: flex; flex-direction: column; height: 100vh; }
.bar { display: flex; justify-content: space-between; align-items: center; padding: 12px 20px; border-bottom: 1px solid #eee; }
.left { display: flex; align-items: center; gap: 16px; }
.who { font-size: 13px; color: #333; }
.view { flex: 1; min-height: 0; overflow: hidden; }
</style>
