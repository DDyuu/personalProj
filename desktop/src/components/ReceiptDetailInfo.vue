<template>
  <div class="detail-body">
    <el-descriptions :column="2" border size="small">
      <el-descriptions-item label="采购单">{{ detail.head.poNo }}</el-descriptions-item>
      <el-descriptions-item label="供应商">{{ detail.head.supplierName }}</el-descriptions-item>
      <el-descriptions-item label="收货日期">{{ detail.head.receiptDate }}</el-descriptions-item>
      <el-descriptions-item label="仓库">{{ detail.head.warehouseName }}</el-descriptions-item>
      <el-descriptions-item label="状态">
        {{ detail.head.status === 'POSTED' ? '已过账' : '草稿' }}
      </el-descriptions-item>
      <el-descriptions-item label="收货金额">
        {{ money(detail.head.receivedAmount) }}
      </el-descriptions-item>
    </el-descriptions>

    <slot name="actions" />

    <h4>收货明细</h4>
    <el-table :data="detail.lines" size="small" border>
      <el-table-column type="index" label="#" width="50" />
      <el-table-column prop="materialCode" label="物料编码" width="110" />
      <el-table-column prop="materialName" label="物料名称" min-width="150" />
      <el-table-column label="数量" width="90" align="right">
        <template #default="{ row }">{{ num(row.qty) }}</template>
      </el-table-column>
      <el-table-column prop="batchNo" label="批次号" width="180" />
      <el-table-column label="单价" width="100" align="right">
        <template #default="{ row }">{{ num(row.unitPrice) }}</template>
      </el-table-column>
      <el-table-column label="金额" width="110" align="right">
        <template #default="{ row }">{{ money(row.amount) }}</template>
      </el-table-column>
    </el-table>
  </div>
</template>

<script setup>
// 收货单详情内容：抽屉与全屏预览内的详情抽屉共用
defineProps({
  detail: { type: Object, required: true }
});

function money(value) {
  return Number(value || 0).toLocaleString('zh-CN', {
    minimumFractionDigits: 2, maximumFractionDigits: 2
  });
}

function num(value) {
  return Number(value || 0).toLocaleString('zh-CN', { maximumFractionDigits: 4 });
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
</style>
