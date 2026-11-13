<template>
  <div class="detail-body">
    <!-- 批次视图：按批次展示库存、成本与库龄 -->
    <el-descriptions v-if="mode === 'batch'" :column="2" border size="small">
      <el-descriptions-item label="物料编码">{{ row.materialCode }}</el-descriptions-item>
      <el-descriptions-item label="物料名称">{{ row.materialName }}</el-descriptions-item>
      <el-descriptions-item label="规格">{{ row.spec || '—' }}</el-descriptions-item>
      <el-descriptions-item label="单位">{{ row.unit || '—' }}</el-descriptions-item>
      <el-descriptions-item label="仓库">{{ row.warehouseName }}</el-descriptions-item>
      <el-descriptions-item label="批次号">{{ row.batchNo }}</el-descriptions-item>
      <el-descriptions-item label="在库数量">{{ num(row.qtyOnHand) }}</el-descriptions-item>
      <el-descriptions-item label="单位成本">{{ num(row.unitCost) }}</el-descriptions-item>
      <el-descriptions-item label="金额">{{ money(row.amount) }}</el-descriptions-item>
      <el-descriptions-item label="入库日期">{{ row.inDate || '—' }}</el-descriptions-item>
      <el-descriptions-item label="库龄">{{ `${row.ageDays} 天` }}</el-descriptions-item>
      <el-descriptions-item label="最近移动日期">{{ row.lastMoveDate || '—' }}</el-descriptions-item>
    </el-descriptions>

    <!-- 流水视图：展示每一次出入库的数量、成本与来源单据 -->
    <el-descriptions v-else :column="2" border size="small">
      <el-descriptions-item label="发生时间">{{ row.occurredAt || '—' }}</el-descriptions-item>
      <el-descriptions-item label="物料编码">{{ row.materialCode }}</el-descriptions-item>
      <el-descriptions-item label="物料名称">{{ row.materialName }}</el-descriptions-item>
      <el-descriptions-item label="仓库">{{ row.warehouseName || '—' }}</el-descriptions-item>
      <el-descriptions-item label="类型">{{ moveLabel(row.moveType) }}</el-descriptions-item>
      <el-descriptions-item label="数量">{{ num(row.qty) }}</el-descriptions-item>
      <el-descriptions-item label="单位成本">{{ num(row.unitCost) }}</el-descriptions-item>
      <el-descriptions-item label="金额">{{ money(row.amount) }}</el-descriptions-item>
      <el-descriptions-item label="来源" :span="2">{{ refLabel(row) }}</el-descriptions-item>
    </el-descriptions>

    <slot name="actions" />
  </div>
</template>

<script setup>
// 库存详情内容：批次 / 流水两种模式共用，抽屉与预览详情抽屉复用
defineProps({
  mode: { type: String, default: 'batch' },
  row: { type: Object, required: true }
});

function money(value) {
  return Number(value || 0).toLocaleString('zh-CN', {
    minimumFractionDigits: 2, maximumFractionDigits: 2
  });
}

function num(value) {
  return Number(value || 0).toLocaleString('zh-CN', { maximumFractionDigits: 4 });
}

function moveLabel(value) {
  if (value === 'IN') return '入库';
  if (value === 'OUT') return '出库';
  if (value === 'ADJ') return '调整';
  return value || '—';
}

// 来源单据：类型 + 单号，缺省显示 —
function refLabel(row) {
  if (row.refType && row.refId) return `${row.refType} #${row.refId}`;
  return row.refType || '—';
}
</script>

<style scoped>
.detail-body {
  display: flex;
  flex-direction: column;
  gap: 14px;
}
</style>
