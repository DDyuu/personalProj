<template>
  <div class="biz-page">
    <!-- 顶部库存概览：批次、物料种类、金额与呆滞情况 -->
    <section class="panel">
      <div class="panel-head">
        <div>
          <p class="kicker">Inventory</p>
          <h3 class="panel-title">库存查询</h3>
          <p class="panel-sub">批次视图看库龄与金额，流水视图看每一次出入库的来源单据。</p>
        </div>
        <el-button size="small" :loading="loading" @click="load">刷新</el-button>
      </div>

      <div class="biz-kpi-row">
        <div class="metric">
          <span class="metric-label">在库批次</span>
          <strong class="metric-value">{{ summary.batchCount }}</strong>
          <span class="metric-note">数量大于 0</span>
        </div>
        <div class="metric">
          <span class="metric-label">物料种类</span>
          <strong class="metric-value">{{ summary.materialCount }}</strong>
          <span class="metric-note">按物料去重</span>
        </div>
        <div class="metric">
          <span class="metric-label">库存总额</span>
          <strong class="metric-value" :title="money(summary.totalAmount)">
            {{ moneyCompact(summary.totalAmount) }}
          </strong>
          <span class="metric-note">数量 × 单位成本</span>
        </div>
        <div class="metric danger">
          <span class="metric-label">呆滞批次</span>
          <strong class="metric-value">{{ summary.slowMovingCount }}</strong>
          <span class="metric-note">库龄 ≥ 180 天</span>
        </div>
      </div>
    </section>

    <!-- 明细区：批次库存 / 库存流水 两种视图切换 -->
    <section class="panel grow">
      <div class="panel-head">
        <div class="biz-toolbar">
          <el-radio-group v-model="mode" size="small" @change="load">
            <el-radio-button value="batch">批次库存</el-radio-button>
            <el-radio-button value="movement">库存流水</el-radio-button>
          </el-radio-group>
          <el-input v-model="keyword" size="small" style="width: 200px"
                    placeholder="物料编码或名称" clearable @keyup.enter="load" />
          <el-select v-if="mode === 'batch'" v-model="warehouseCode" size="small"
                     style="width: 170px" clearable placeholder="全部仓库" @change="load">
            <el-option v-for="item in warehouses" :key="item.code"
                       :label="`${item.code} · ${item.name}`" :value="item.code" />
          </el-select>
          <el-select v-else v-model="moveType" size="small" style="width: 140px"
                     clearable placeholder="全部类型" @change="load">
            <el-option label="入库" value="IN" />
            <el-option label="出库" value="OUT" />
            <el-option label="调整" value="ADJ" />
          </el-select>
        </div>
        <el-button size="small" @click="previewVisible = true">全屏预览</el-button>
      </div>

      <p v-if="error" class="error-text">{{ error }}</p>

      <!-- 批次视图：展示库龄标签，超过 180 天标红 -->
      <!-- 流水视图：展示出入库类型与来源单据 -->
      <InventoryTable :mode="mode" :rows="rows" :loading="loading" fill
                      @row-click="openDetail" />
    </section>

    <!-- 常规详情抽屉：点行在右侧看当前批次 / 流水的完整字段 -->
    <el-drawer v-model="detailVisible" size="520px" modal-class="detail-backdrop"
               class="detail-drawer" :title="detailTitle">
      <InventoryDetailInfo v-if="detailRow" :mode="detailMode" :row="detailRow">
        <template #actions>
          <div class="biz-toolbar">
            <el-button size="small" @click="askAgentFromDetail">问 Agent</el-button>
          </div>
        </template>
      </InventoryDetailInfo>
    </el-drawer>

    <!-- 全屏预览：占满整个窗口，主区窄时也能一次看全所有列；点行浮层看详情 -->
    <TablePreviewDialog v-model="previewVisible" :title="previewTitle"
                        :subtitle="previewSubtitle" :count="rows.length">
      <InventoryTable :mode="mode" :rows="rows" :loading="loading"
                      @row-click="openPreviewDetail"
                      height="calc(100vh - 230px)" />
    </TablePreviewDialog>

    <!-- 预览详情抽屉：浮在全屏预览之上，与常规详情保持一致 -->
    <el-drawer v-model="previewDetailVisible" size="520px"
               modal-class="detail-backdrop"
               append-to-body :z-index="3000" class="detail-drawer"
               :title="previewDetailTitle">
      <InventoryDetailInfo v-if="previewRow" :mode="previewMode" :row="previewRow">
        <template #actions>
          <div class="biz-toolbar">
            <el-button size="small" @click="askAgentFromPreview">问 Agent</el-button>
          </div>
        </template>
      </InventoryDetailInfo>
    </el-drawer>
  </div>
</template>

<script setup>
import { computed, onMounted, reactive, ref, watch } from 'vue';
import {
  getStockSummary, listMasterWarehouses, listStockBatches, listStockMovements
} from '../api';
import { askAgent } from '../workbenchState';
import InventoryTable from '../components/InventoryTable.vue';
import InventoryDetailInfo from '../components/InventoryDetailInfo.vue';
import TablePreviewDialog from '../components/TablePreviewDialog.vue';

const props = defineProps({ session: { type: Object, required: true } });

// 视图状态
const loading = ref(false);
const error = ref('');
const mode = ref('batch');
const keyword = ref('');
const warehouseCode = ref('');
const moveType = ref('');
const batches = ref([]);
const movements = ref([]);
const warehouses = ref([]);
// 顶部概览指标
const summary = reactive({
  batchCount: 0,
  materialCount: 0,
  totalAmount: 0,
  slowMovingCount: 0
});

// 当前视图对应的数据行，用于空态判断
const rows = computed(() => (mode.value === 'batch' ? batches.value : movements.value));

// 全屏预览：同一份数据换到宽弹层里展示
const previewVisible = ref(false);
const previewTitle = computed(() => (
  mode.value === 'batch' ? '批次库存 · 全表预览' : '库存流水 · 全表预览'
));
const previewSubtitle = computed(() => {
  const filters = [];
  if (keyword.value) filters.push(`物料：${keyword.value}`);
  if (mode.value === 'batch' && warehouseCode.value) {
    filters.push(`仓库：${warehouseCode.value}`);
  }
  if (mode.value === 'movement' && moveType.value) {
    filters.push(`类型：${moveType.value}`);
  }
  return filters.length ? filters.join(' · ') : '未设置筛选条件';
});

// 常规详情抽屉：记录点击行与当时的视图模式，避免切换视图后标题错乱
const detailVisible = ref(false);
const detailRow = ref(null);
const detailMode = ref('batch');
const detailTitle = computed(() => (detailMode.value === 'batch'
  ? `批次 ${detailRow.value?.batchNo || ''}`
  : `库存流水 #${detailRow.value?.id || ''}`));

// 预览详情抽屉：浮在全屏预览之上
const previewDetailVisible = ref(false);
const previewRow = ref(null);
const previewMode = ref('batch');
const previewDetailTitle = computed(() => (previewMode.value === 'batch'
  ? `批次 ${previewRow.value?.batchNo || ''}`
  : `库存流水 #${previewRow.value?.id || ''}`));

/** 主表格点行：打开常规详情抽屉 */
function openDetail(row) {
  detailMode.value = mode.value;
  detailRow.value = row;
  detailVisible.value = true;
}

/** 全屏预览内点行：打开预览详情抽屉，不关闭预览 */
function openPreviewDetail(row) {
  previewMode.value = mode.value;
  previewRow.value = row;
  previewDetailVisible.value = true;
}

// 关闭全屏预览时一并收起预览详情抽屉
watch(previewVisible, (open) => {
  if (!open) {
    previewDetailVisible.value = false;
    previewRow.value = null;
  }
});

/** 先收起详情抽屉，否则模态遮罩会盖住右侧 Agent 停靠栏，用户看不到预填结果。 */
function askAgentFromDetail() {
  const materialCode = detailRow.value?.materialCode;
  detailVisible.value = false;
  if (materialCode) askAgent(materialCode);
}

/** 预览里问 Agent：先关详情抽屉和预览，再切到右栏追踪并预填物料编码 */
function askAgentFromPreview() {
  const materialCode = previewRow.value?.materialCode;
  previewDetailVisible.value = false;
  previewVisible.value = false;
  if (materialCode) askAgent(materialCode);
}

// 金额格式化：保留两位小数
function money(value) {
  return Number(value || 0).toLocaleString('zh-CN', {
    minimumFractionDigits: 2, maximumFractionDigits: 2
  });
}

/** 千万级金额用万/亿显示，精确值放进 title，避免 KPI 卡片溢出。 */
function moneyCompact(value) {
  const num = Number(value || 0);
  if (Math.abs(num) >= 100000000) return `${(num / 100000000).toFixed(2)} 亿`;
  if (Math.abs(num) >= 10000) return `${(num / 10000).toFixed(2)} 万`;
  return money(num);
}

// 按当前视图与筛选条件加载明细数据
async function load() {
  loading.value = true;
  error.value = '';
  try {
    if (mode.value === 'batch') {
      const data = await listStockBatches(props.session.token, {
        keyword: keyword.value,
        warehouseCode: warehouseCode.value,
        limit: 200
      });
      batches.value = data.items || [];
    } else {
      const data = await listStockMovements(props.session.token, {
        keyword: keyword.value,
        moveType: moveType.value,
        limit: 200
      });
      movements.value = data.items || [];
    }
  } catch (e) {
    error.value = e.message;
  } finally {
    loading.value = false;
  }
}

// 加载顶部库存概览
async function loadSummary() {
  try {
    const data = await getStockSummary(props.session.token);
    Object.assign(summary, data);
  } catch (e) {
    error.value = e.message;
  }
}

// 加载仓库下拉数据，失败时保持为空不影响主流程
async function loadWarehouses() {
  try {
    const data = await listMasterWarehouses(props.session.token);
    warehouses.value = data.items || [];
  } catch {
    warehouses.value = [];
  }
}

onMounted(() => {
  loadSummary();
  loadWarehouses();
  load();
});
</script>
