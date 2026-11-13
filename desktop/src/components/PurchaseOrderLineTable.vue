<template>
  <el-table :data="rows" size="small" border :max-height="maxHeight">
    <el-table-column prop="lineNo" label="#" width="46" />
    <el-table-column prop="materialCode" label="物料编码" width="110" />
    <el-table-column prop="materialName" label="物料名称" min-width="150" />
    <el-table-column label="数量" width="90" align="right">
      <template #default="{ row }">{{ num(row.qty) }}</template>
    </el-table-column>
    <el-table-column label="已收" width="90" align="right">
      <template #default="{ row }">{{ num(row.receivedQty) }}</template>
    </el-table-column>
    <el-table-column label="未收" width="90" align="right">
      <template #default="{ row }">{{ num(row.openQty) }}</template>
    </el-table-column>
    <el-table-column label="单价" width="100" align="right">
      <template #default="{ row }">{{ num(row.unitPrice) }}</template>
    </el-table-column>
    <el-table-column label="金额" width="110" align="right">
      <template #default="{ row }">{{ money(row.amount) }}</template>
    </el-table-column>
  </el-table>
</template>

<script setup>
defineProps({
  rows: { type: Array, default: () => [] },
  maxHeight: { type: [String, Number], default: null }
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
