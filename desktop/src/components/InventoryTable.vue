<template>
  <!-- 虚拟滚动表格：批次视图展示库龄标签，流水视图展示出入库类型与来源单据 -->
  <div v-loading="loading" class="virtual-table" :class="{ 'is-fill': fill }"
       :style="fill ? undefined : { height }">
    <el-auto-resizer>
      <template #default="{ height: innerHeight, width }">
        <el-table-v2 :columns="fitColumns(width, columns)" :data="rows" :width="width" :height="innerHeight"
                     :row-height="44" :header-height="40" :cache="12"
                     fixed row-key="id" :row-event-handlers="rowEventHandlers">
          <template #empty>
            <div class="virtual-empty">没有数据</div>
          </template>
        </el-table-v2>
      </template>
    </el-auto-resizer>
  </div>
</template>

<script setup>
import { computed, h } from 'vue';
import { ElTag } from 'element-plus';

const props = defineProps({
  mode: { type: String, default: 'batch' },
  rows: { type: Array, default: () => [] },
  loading: { type: Boolean, default: false },
  height: { type: String, default: 'calc(100vh - 490px)' },
  fill: { type: Boolean, default: false },
  clickable: { type: Boolean, default: true }
});

const emit = defineEmits(['row-click']);

// 行点击交给父级处理，预览场景可关闭
const rowEventHandlers = {
  onClick: ({ rowData }) => {
    if (props.clickable) emit('row-click', rowData);
  }
};

// 金额格式化：保留两位小数
function money(value) {
  return Number(value || 0).toLocaleString('zh-CN', {
    minimumFractionDigits: 2, maximumFractionDigits: 2
  });
}

// 数量格式化：最多四位小数
function num(value) {
  return Number(value || 0).toLocaleString('zh-CN', { maximumFractionDigits: 4 });
}

function moveLabel(value) {
  if (value === 'IN') return '入库';
  if (value === 'OUT') return '出库';
  return '调整';
}

/** 表格里把 ISO 时间压成 YYYY-MM-DD HH:mm，避免长串被截断 */
function formatTime(value) {
  if (!value) return '—';
  const date = new Date(value);
  if (Number.isNaN(date.getTime())) return String(value);
  const pad = (n) => String(n).padStart(2, '0');
  return `${date.getFullYear()}-${pad(date.getMonth() + 1)}-${pad(date.getDate())} `
    + `${pad(date.getHours())}:${pad(date.getMinutes())}`;
}

// 批次视图：物料、仓库、数量与库龄
const batchColumns = [
  { key: 'materialCode', dataKey: 'materialCode', title: '物料编码', width: 110, minWidth: 90 },
  { key: 'materialName', dataKey: 'materialName', title: '物料名称', width: 150, minWidth: 90 },
  { key: 'spec', dataKey: 'spec', title: '规格', width: 120, minWidth: 80 },
  { key: 'warehouseName', dataKey: 'warehouseName', title: '仓库', width: 110, minWidth: 70 },
  { key: 'batchNo', dataKey: 'batchNo', title: '批次号', width: 190, minWidth: 104 },
  {
    key: 'qtyOnHand', dataKey: 'qtyOnHand', title: '在库数量', width: 110, minWidth: 80,
    align: 'right',
    cellRenderer: ({ rowData }) => h('span', num(rowData.qtyOnHand))
  },
  {
    key: 'unitCost', dataKey: 'unitCost', title: '单位成本', width: 110, minWidth: 80,
    align: 'right',
    cellRenderer: ({ rowData }) => h('span', num(rowData.unitCost))
  },
  {
    key: 'amount', dataKey: 'amount', title: '金额', width: 120, minWidth: 90, align: 'right',
    cellRenderer: ({ rowData }) => h('span', money(rowData.amount))
  },
  { key: 'inDate', dataKey: 'inDate', title: '入库日期', width: 110, minWidth: 114 },
  {
    key: 'ageDays', dataKey: 'ageDays', title: '库龄', width: 90, minWidth: 70, align: 'right',
    cellRenderer: ({ rowData }) => h(ElTag, {
      type: rowData.ageDays >= 180 ? 'danger' : 'info', size: 'small'
    }, () => `${rowData.ageDays} 天`)
  }
];

// 流水视图：发生时间、类型、数量与来源单据
const movementColumns = [
  {
    key: 'occurredAt', dataKey: 'occurredAt', title: '发生时间', width: 200, minWidth: 164,
    cellRenderer: ({ rowData }) => h('span', formatTime(rowData.occurredAt))
  },
  { key: 'materialCode', dataKey: 'materialCode', title: '物料编码', width: 110, minWidth: 90 },
  { key: 'materialName', dataKey: 'materialName', title: '物料名称', width: 150, minWidth: 90 },
  { key: 'warehouseName', dataKey: 'warehouseName', title: '仓库', width: 110, minWidth: 70 },
  {
    key: 'moveType', dataKey: 'moveType', title: '类型', width: 80, minWidth: 64,
    cellRenderer: ({ rowData }) => h(ElTag, {
      type: rowData.moveType === 'IN' ? 'success' : 'info', size: 'small'
    }, () => moveLabel(rowData.moveType))
  },
  {
    key: 'qty', dataKey: 'qty', title: '数量', width: 100, minWidth: 70, align: 'right',
    cellRenderer: ({ rowData }) => h('span', num(rowData.qty))
  },
  {
    key: 'amount', dataKey: 'amount', title: '金额', width: 120, minWidth: 90, align: 'right',
    cellRenderer: ({ rowData }) => h('span', money(rowData.amount))
  },
  {
    key: 'refType', dataKey: 'refType', title: '来源', width: 150, minWidth: 90,
    cellRenderer: ({ rowData }) => h('span', rowData.refId
      ? `${rowData.refType || '—'} #${rowData.refId}`
      : (rowData.refType || '—'))
  }
];

// 按当前视图切换列定义
const columns = computed(() => (props.mode === 'batch' ? batchColumns : movementColumns));

/** 先满足最小列宽，再把剩余宽度按比例分配，保证表格铺满主区且关键列不被压坏 */
function fitColumns(width, list) {
  const total = list.reduce((sum, col) => sum + col.width, 0);
  if (!width) return list;
  if (width >= total) {
    // 容器比基准总宽更宽：按比例放大，余数补给末列，全屏预览时右侧不留空白列
    let used = 0;
    return list.map((col, index) => {
      if (index === list.length - 1) return { ...col, width: width - used };
      const scaled = Math.floor(col.width * width / total);
      used += scaled;
      return { ...col, width: scaled };
    });
  }
  const minTotal = list.reduce((sum, col) => sum + (col.minWidth || 64), 0);
  if (width <= minTotal) {
    // 容器比最小总宽还窄时，按比例压缩最小宽度，保证不出现横向滚动
    const scale = width / minTotal;
    return list.map((col) => ({
      ...col,
      width: Math.max(44, Math.round((col.minWidth || 64) * scale))
    }));
  }
  const extra = width - minTotal;
  const flexTotal = list.reduce(
    (sum, col) => sum + Math.max(0, col.width - (col.minWidth || 64)), 0
  );
  return list.map((col) => {
    const min = col.minWidth || 64;
    const flexible = Math.max(0, col.width - min);
    return {
      ...col,
      width: min + (flexTotal ? Math.round(flexible * extra / flexTotal) : 0)
    };
  });
}
</script>
