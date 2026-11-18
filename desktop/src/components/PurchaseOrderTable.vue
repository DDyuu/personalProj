<template>
  <!-- 虚拟滚动表格：采购订单列表，点击行查看详情 -->
  <div v-loading="loading" class="virtual-table" :class="{ 'is-fill': fill }"
       :style="fill ? undefined : { height }">
    <el-auto-resizer>
      <template #default="{ height: innerHeight, width }">
        <el-table-v2 :columns="fitColumns(width)" :data="rows" :width="width" :height="innerHeight"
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
import { h } from 'vue';
import { ElTag } from 'element-plus';

const props = defineProps({
  rows: { type: Array, default: () => [] },
  loading: { type: Boolean, default: false },
  height: { type: String, default: 'calc(100vh - 490px)' },
  fill: { type: Boolean, default: false },
  clickable: { type: Boolean, default: true },
  pendingIds: { type: Array, default: () => [] }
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

const columns = [
  { key: 'poNo', dataKey: 'poNo', title: '采购单号', width: 200, minWidth: 110 },
  { key: 'supplierName', dataKey: 'supplierName', title: '供应商', width: 150, minWidth: 90 },
  { key: 'orderDate', dataKey: 'orderDate', title: '下单日期', width: 110, minWidth: 114 },
  { key: 'expectedDate', dataKey: 'expectedDate', title: '交期', width: 110, minWidth: 114 },
  {
    key: 'status', dataKey: 'status', title: '状态', width: 100, minWidth: 70,
    cellRenderer: ({ rowData }) => h(ElTag, {
      type: statusTag(rowData.status), size: 'small'
    }, () => statusLabel(rowData.status))
  },
  {
    key: 'approval', title: '审批', width: 90, minWidth: 64,
    cellRenderer: ({ rowData }) => (props.pendingIds || []).includes(rowData.id)
      ? h(ElTag, { type: 'warning', size: 'small' }, () => '审批中')
      : h('span', { class: 'muted' }, '—')
  },
  {
    key: 'receivedQty', dataKey: 'receivedQty', title: '收货进度', width: 130, minWidth: 80,
    align: 'right',
    cellRenderer: ({ rowData }) => h('span', `${num(rowData.receivedQty)} / ${num(rowData.totalQty)}`)
  },
  {
    key: 'totalAmount', dataKey: 'totalAmount', title: '金额', width: 130, minWidth: 90,
    align: 'right',
    cellRenderer: ({ rowData }) => h('span', money(rowData.totalAmount))
  },
  {
    key: 'createdByAgent', dataKey: 'createdByAgent', title: '来源', width: 90, minWidth: 64,
    cellRenderer: ({ rowData }) => h('span', { class: 'muted' },
      rowData.createdByAgent ? 'Agent' : '人工')
  }
];

/** 先满足最小列宽，再把剩余宽度按比例分配，保证表格铺满主区且关键列不被压坏 */
function fitColumns(width) {
  const total = columns.reduce((sum, col) => sum + col.width, 0);
  if (!width) return columns;
  if (width >= total) {
    // 容器比基准总宽更宽：按比例放大，余数补给末列，全屏预览时右侧不留空白列
    let used = 0;
    return columns.map((col, index) => {
      if (index === columns.length - 1) return { ...col, width: width - used };
      const scaled = Math.floor(col.width * width / total);
      used += scaled;
      return { ...col, width: scaled };
    });
  }
  const minTotal = columns.reduce((sum, col) => sum + (col.minWidth || 64), 0);
  if (width <= minTotal) {
    // 容器比最小总宽还窄时，按比例压缩最小宽度，保证不出现横向滚动
    const scale = width / minTotal;
    return columns.map((col) => ({
      ...col,
      width: Math.max(44, Math.round((col.minWidth || 64) * scale))
    }));
  }
  const extra = width - minTotal;
  const flexTotal = columns.reduce(
    (sum, col) => sum + Math.max(0, col.width - (col.minWidth || 64)), 0
  );
  return columns.map((col) => {
    const min = col.minWidth || 64;
    const flexible = Math.max(0, col.width - min);
    return {
      ...col,
      width: min + (flexTotal ? Math.round(flexible * extra / flexTotal) : 0)
    };
  });
}

</script>
