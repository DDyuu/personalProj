<template>
  <p v-if="active" class="task-status">
    <span class="task-status-dot"></span>{{ text }}
  </p>
</template>

<script setup>
defineProps({
  active: { type: Boolean, default: false },
  text: { type: String, default: '任务执行中…' }
});
</script>

<style scoped>
.task-status {
  display: flex;
  align-items: center;
  gap: 8px;
  margin: 14px 0 0;
  color: var(--muted);
  font-size: 12px;
}

.task-status-dot {
  width: 6px;
  height: 6px;
  border-radius: 50%;
  background: var(--accent);
  animation: soft-pulse 1.2s ease-in-out infinite;
}
</style>
