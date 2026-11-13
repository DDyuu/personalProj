<template>
  <div class="detail-body">
    <el-descriptions :column="2" border size="small">
      <el-descriptions-item label="供应商">{{ detail.head.supplierName }}</el-descriptions-item>
      <el-descriptions-item label="状态">{{ statusLabel(detail.head.status) }}</el-descriptions-item>
      <el-descriptions-item label="下单日期">{{ detail.head.orderDate }}</el-descriptions-item>
      <el-descriptions-item label="交期">{{ detail.head.expectedDate || '—' }}</el-descriptions-item>
      <el-descriptions-item label="总数量">{{ num(detail.head.totalQty) }}</el-descriptions-item>
      <el-descriptions-item label="已收数量">{{ num(detail.head.receivedQty) }}</el-descriptions-item>
      <el-descriptions-item label="金额" :span="2">
        {{ money(detail.head.totalAmount) }}
      </el-descriptions-item>
    </el-descriptions>

    <slot name="actions" />

    <div class="detail-section-head">
      <h4>采购明细</h4>
      <el-button v-if="showLinePreview" link type="primary" size="small"
                 @click="emit('preview-lines')">全屏查看</el-button>
    </div>
    <PurchaseOrderLineTable :rows="detail.lines" />

    <h4>关联收货单</h4>
    <el-table v-if="detail.receipts.length" :data="detail.receipts" size="small" border>
      <el-table-column prop="grnNo" label="收货单号" width="200" />
      <el-table-column prop="receiptDate" label="收货日期" width="110" />
      <el-table-column prop="warehouseName" label="仓库" min-width="120" />
      <el-table-column label="状态" width="100">
        <template #default="{ row }">{{ row.status === 'POSTED' ? '已过账' : '草稿' }}</template>
      </el-table-column>
      <el-table-column label="数量" width="100" align="right">
        <template #default="{ row }">{{ num(row.receivedQty) }}</template>
      </el-table-column>
    </el-table>
    <div v-if="!detail.receipts.length" class="empty-state">还没有关联收货单</div>
  </div>
</template>

<script setup>
import PurchaseOrderLineTable from './PurchaseOrderLineTable.vue';

defineProps({
  detail: { type: Object, required: true },
  showLinePreview: { type: Boolean, default: true }
});

const emit = defineEmits(['preview-lines']);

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
</script>

<style scoped>
.detail-body {
  display: flex;
  flex-direction: column;
  gap: 14px;
}

.detail-body h4 {
  margin: 4px 0 0;
  font-size: 15px;
}

.detail-section-head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
}
</style>
