<template>
  <el-table v-loading="loading" :data="rows" size="small" border
            :highlight-current-row="clickable" :max-height="maxHeight"
            @row-click="onRowClick">
    <el-table-column prop="grnNo" label="收货单号" width="210" show-overflow-tooltip />
    <el-table-column prop="poNo" label="采购单号" width="190" show-overflow-tooltip />
    <el-table-column prop="supplierName" label="供应商" min-width="150" />
    <el-table-column prop="receiptDate" label="收货日期" width="110" />
    <el-table-column prop="warehouseName" label="仓库" width="120" />
    <el-table-column label="状态" width="100">
      <template #default="{ row }">
        <el-tag :type="row.status === 'POSTED' ? 'success' : 'info'" size="small">
          {{ row.status === 'POSTED' ? '已过账' : '草稿' }}
        </el-tag>
      </template>
    </el-table-column>
    <el-table-column label="收货数量" width="110" align="right">
      <template #default="{ row }">{{ num(row.receivedQty) }}</template>
    </el-table-column>
    <el-table-column label="收货金额" width="130" align="right">
      <template #default="{ row }">{{ money(row.receivedAmount) }}</template>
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
</script>
