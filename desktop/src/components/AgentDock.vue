<template>
  <aside class="agent-dock" :class="`is-${agentDock.mode}`">
    <div v-show="agentDock.mode === 'collapsed'" class="collapsed-body">
      <button v-for="item in tabs" :key="item.key" type="button" class="agent-dock-icon"
              :title="item.label" @click="openTab(item.key)">{{ item.short }}</button>
      <el-dropdown trigger="click" @command="emit('open-overlay', $event)">
        <button type="button" class="agent-dock-icon" title="更多">＋</button>
        <template #dropdown>
          <el-dropdown-menu>
            <el-dropdown-item command="entry">单据录入</el-dropdown-item>
            <el-dropdown-item command="entry-chat">对话录入</el-dropdown-item>
            <el-dropdown-item command="supplier-risk">供应商风险</el-dropdown-item>
          </el-dropdown-menu>
        </template>
      </el-dropdown>
      <button type="button" class="agent-dock-icon" title="展开"
              @click="agentDock.mode = 'normal'">»</button>
    </div>

    <div v-show="agentDock.mode !== 'collapsed'" class="agent-dock-head">
      <div class="agent-dock-tabs">
        <button v-for="item in tabs" :key="item.key" type="button"
                class="agent-dock-tab" :class="{ active: agentDock.tab === item.key }"
                @click="agentDock.tab = item.key">{{ item.label }}</button>
      </div>
      <div class="agent-dock-actions">
        <el-dropdown trigger="click" @command="emit('open-overlay', $event)">
          <button type="button" class="agent-dock-icon" title="更多场景">＋</button>
          <template #dropdown>
            <el-dropdown-menu>
              <el-dropdown-item command="entry">单据录入</el-dropdown-item>
              <el-dropdown-item command="entry-chat">对话录入</el-dropdown-item>
              <el-dropdown-item command="supplier-risk">供应商风险</el-dropdown-item>
            </el-dropdown-menu>
          </template>
        </el-dropdown>
        <button type="button" class="agent-dock-icon" title="展宽"
                @click="agentDock.mode = agentDock.mode === 'wide' ? 'normal' : 'wide'">
          {{ agentDock.mode === 'wide' ? '⇤' : '⇥' }}
        </button>
        <button type="button" class="agent-dock-icon" title="收起"
                @click="agentDock.mode = 'collapsed'">»</button>
      </div>
    </div>

    <div v-show="agentDock.mode !== 'collapsed'" class="agent-dock-body">
      <ChatView v-show="agentDock.tab === 'chat'" :session="session" compact />
      <AssistantView v-show="agentDock.tab === 'assistant'" :session="session" compact />
      <TrackView v-show="agentDock.tab === 'track'" :session="session" compact
                 :prefill="agentDock.pendingTarget" />
    </div>
  </aside>
</template>

<script setup>
import ChatView from '../views/ChatView.vue';
import AssistantView from '../views/AssistantView.vue';
import TrackView from '../views/TrackView.vue';
import { agentDock } from '../workbenchState';

defineProps({ session: { type: Object, required: true } });
const emit = defineEmits(['open-overlay']);

const tabs = [
  { key: 'chat', short: '问', label: '问数' },
  { key: 'assistant', short: '助', label: '助手' },
  { key: 'track', short: '追', label: '追踪' }
];

function openTab(key) {
  agentDock.tab = key;
  agentDock.mode = 'normal';
}
</script>

<style scoped>
.collapsed-body {
  display: flex;
  flex-direction: column;
  align-items: center;
  gap: 8px;
  padding-top: 18px;
}
</style>
