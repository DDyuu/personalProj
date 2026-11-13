<template>
  <el-table v-loading="loading" :data="rows" size="small" border
            :highlight-current-row="clickable" :max-height="maxHeight"
            @row-click="onRowClick">
    <el-table-column prop="poNo" label="采购单号" width="200" show-overflow-tooltip />
    <el-table-column prop="supplierName" label="供应商" min-width="150" />
    <el-table-column prop="orderDate" label="下单日期" width="110" />
    <el-table-column prop="expectedDate" label="交期" width="110" />
    <el-table-column label="状态" width="100">
      <template #default="{ row }">
        <el-tag :type="statusTag(row.status)" size="small">{{ statusLabel(row.status) }}</el-tag>
      </template>
    </el-table-column>
    <el-table-column label="收货进度" width="130" align="right">
      <template #default="{ row }">{{ num(row.receivedQty) }} / {{ num(row.totalQty) }}</template>
    </el-table-column>
    <el-table-column label="金额" width="130" align="right">
      <template #default="{ row }">{{ money(row.totalAmount) }}</template>
    </el-table-column>
    <el-table-column label="来源" width="90">
      <template #default="{ row }">
        <span class="muted">{{ row.createdByAgent ? 'Agent' : '人工' }}</span>
      </template>
    </el-table-column>
  </el-table>
</template>

<script setup>
const props = defineProps({
  rows: { type: Array, default: () => [] },
  loading: { type: Boolean, default: false },
  maxHeight: { type: [String, Number], default: null },
  clickable: { type: Boolean, default: true }
});

const emit = defineEmits(['row-click']);

function onRowClick(row) {
  if (props.clickable) emit('row-click', row);
}

function money(value) {
  return Number(value || 0).toLocaleString('zh-CN', {
    minimumFractionDigits: 2, maximumFractionDigits: 2
  });
}

function num(value) {
  return Number(value || 0).toLocaleString('zh-CN', { maximumFractionDigits: 4 });
}

function statusLabel(value) {
  if (value === 'DRAFT') return '草稿';
  if (value === 'APPROVED') return '已审批';
  if (value === 'RECEIVED') return '已收货';
  if (value === 'CLOSED') return '已关闭';
  return value || '—';
}

function statusTag(value) {
  if (value === 'DRAFT') return 'info';
  if (value === 'APPROVED' || value === 'RECEIVED') return 'success';
  return '';
}
</script>
