<template>
  <!-- 批次视图：展示库龄标签，超过 180 天标红 -->
  <el-table v-if="mode === 'batch'" v-loading="loading" :data="rows" size="small" border
            :max-height="maxHeight">
    <el-table-column prop="materialCode" label="物料编码" width="110" />
    <el-table-column prop="materialName" label="物料名称" min-width="150" />
    <el-table-column prop="spec" label="规格" width="120" />
    <el-table-column prop="warehouseName" label="仓库" width="110" />
    <el-table-column prop="batchNo" label="批次号" width="190" show-overflow-tooltip />
    <el-table-column label="在库数量" width="110" align="right">
      <template #default="{ row }">{{ num(row.qtyOnHand) }}</template>
    </el-table-column>
    <el-table-column label="单位成本" width="110" align="right">
      <template #default="{ row }">{{ num(row.unitCost) }}</template>
    </el-table-column>
    <el-table-column label="金额" width="120" align="right">
      <template #default="{ row }">{{ money(row.amount) }}</template>
    </el-table-column>
    <el-table-column prop="inDate" label="入库日期" width="110" />
    <el-table-column label="库龄" width="90" align="right">
      <template #default="{ row }">
        <el-tag :type="row.ageDays >= 180 ? 'danger' : 'info'" size="small">
          {{ row.ageDays }} 天
        </el-tag>
      </template>
    </el-table-column>
  </el-table>

  <!-- 流水视图：展示出入库类型与来源单据 -->
  <el-table v-else v-loading="loading" :data="rows" size="small" border
            :max-height="maxHeight">
    <el-table-column prop="occurredAt" label="发生时间" width="200" show-overflow-tooltip />
    <el-table-column prop="materialCode" label="物料编码" width="110" />
    <el-table-column prop="materialName" label="物料名称" min-width="150" />
    <el-table-column prop="warehouseName" label="仓库" width="110" />
    <el-table-column label="类型" width="80">
      <template #default="{ row }">
        <el-tag :type="row.moveType === 'IN' ? 'success' : 'info'" size="small">
          {{ moveLabel(row.moveType) }}
        </el-tag>
      </template>
    </el-table-column>
    <el-table-column label="数量" width="100" align="right">
      <template #default="{ row }">{{ num(row.qty) }}</template>
    </el-table-column>
    <el-table-column label="金额" width="120" align="right">
      <template #default="{ row }">{{ money(row.amount) }}</template>
    </el-table-column>
    <el-table-column label="来源" width="150">
      <template #default="{ row }">
        {{ row.refType || '—' }} {{ row.refId ? `#${row.refId}` : '' }}
      </template>
    </el-table-column>
  </el-table>
</template>

<script setup>
defineProps({
  mode: { type: String, default: 'batch' },
  rows: { type: Array, default: () => [] },
  loading: { type: Boolean, default: false },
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

function moveLabel(value) {
  if (value === 'IN') return '入库';
  if (value === 'OUT') return '出库';
  return '调整';
}
</script>
