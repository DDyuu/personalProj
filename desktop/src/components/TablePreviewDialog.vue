<template>
  <!-- 全屏预览：占满整个窗口，用于在窄主区之外一次性看全表格 -->
  <el-dialog :model-value="modelValue" fullscreen append-to-body :title="title"
             class="table-preview-dialog" modal-class="preview-backdrop"
             @update:model-value="emit('update:modelValue', $event)">
    <div class="preview-head">
      <span class="preview-sub">{{ subtitle }}</span>
      <span class="preview-count">共 {{ count }} 行</span>
    </div>
    <div class="preview-body">
      <slot />
    </div>
    <template #footer>
      <el-button @click="emit('update:modelValue', false)">关闭</el-button>
    </template>
  </el-dialog>
</template>

<script setup>
defineProps({
  modelValue: { type: Boolean, default: false },
  title: { type: String, default: '全表预览' },
  subtitle: { type: String, default: '' },
  count: { type: Number, default: 0 }
});

const emit = defineEmits(['update:modelValue']);
</script>
