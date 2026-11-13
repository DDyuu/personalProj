<template>
  <div class="biz-page">
    <section class="panel">
      <div class="panel-head">
        <div>
          <p class="kicker">Purchase order</p>
          <h3 class="panel-title">采购订单</h3>
          <p class="panel-sub">人工新建的单据从草稿开始，审批后才允许生成收货单。</p>
        </div>
        <div class="biz-toolbar">
          <el-select v-model="status" size="small" style="width: 140px" @change="load">
            <el-option label="全部状态" value="" />
            <el-option label="草稿" value="DRAFT" />
            <el-option label="已审批" value="APPROVED" />
            <el-option label="已收货" value="RECEIVED" />
            <el-option label="已关闭" value="CLOSED" />
          </el-select>
          <el-input v-model="keyword" size="small" style="width: 200px"
                    placeholder="单号或供应商" clearable @keyup.enter="load" />
          <el-button size="small" :loading="loading" @click="load">刷新</el-button>
          <el-button type="primary" size="small" @click="createVisible = true">新建采购单</el-button>
          <el-button size="small" @click="previewVisible = true">全屏预览</el-button>
        </div>
      </div>

      <p v-if="error" class="error-text">{{ error }}</p>

      <PurchaseOrderTable :rows="orders" :loading="loading"
                          @row-click="(row) => openDetail(row.id)" />
      <div v-if="!loading && !orders.length" class="empty-state">没有采购订单</div>
    </section>

    <el-drawer v-model="detailVisible" size="620px" :title="detail?.head?.poNo || '采购单详情'">
      <div v-if="detail" class="detail-body">
        <el-descriptions :column="2" border size="small">
          <el-descriptions-item label="供应商">{{ detail.head.supplierName }}</el-descriptions-item>
          <el-descriptions-item label="状态">
            {{ statusLabel(detail.head.status) }}
          </el-descriptions-item>
          <el-descriptions-item label="下单日期">{{ detail.head.orderDate }}</el-descriptions-item>
          <el-descriptions-item label="交期">{{ detail.head.expectedDate || '—' }}</el-descriptions-item>
          <el-descriptions-item label="总数量">{{ num(detail.head.totalQty) }}</el-descriptions-item>
          <el-descriptions-item label="已收数量">{{ num(detail.head.receivedQty) }}</el-descriptions-item>
          <el-descriptions-item label="金额" :span="2">
            {{ money(detail.head.totalAmount) }}
          </el-descriptions-item>
        </el-descriptions>

        <div class="biz-toolbar">
          <el-button v-if="detail.head.status === 'DRAFT'" type="primary" size="small"
                     :loading="approving" @click="approve">审批</el-button>
          <el-button v-if="detail.head.status === 'APPROVED'" size="small"
                     @click="receiptVisible = true">生成收货单</el-button>
          <el-button size="small" @click="askAgentFromDetail">问 Agent</el-button>
        </div>

        <h4>采购明细</h4>
        <el-table :data="detail.lines" size="small" border>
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

        <h4>关联收货单</h4>
        <el-table :data="detail.receipts" size="small" border>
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
    </el-drawer>

    <CreatePurchaseOrderDialog v-model="createVisible" :session="session" @created="load" />
    <CreateReceiptDialog v-model="receiptVisible" :session="session" :po-detail="detail"
                         @created="onReceiptCreated" />

    <!-- 全屏预览：占满整个窗口，主区窄时也能一次看全所有列 -->
    <TablePreviewDialog v-model="previewVisible" title="采购订单 · 全表预览"
                        :subtitle="previewSubtitle" :count="orders.length">
      <PurchaseOrderTable :rows="orders" :loading="loading" :clickable="false"
                          max-height="calc(100vh - 230px)" />
    </TablePreviewDialog>
  </div>
</template>

<script setup>
import { computed, onMounted, ref, watch } from 'vue';
import { ElMessage } from 'element-plus';
import {
  getPurchaseOrder, listPurchaseOrders, postPoApprove
} from '../api';
import { askAgent, bizNav, takeOrderCreate, takeOrderFocus } from '../workbenchState';
import CreatePurchaseOrderDialog from '../components/CreatePurchaseOrderDialog.vue';
import CreateReceiptDialog from '../components/CreateReceiptDialog.vue';
import PurchaseOrderTable from '../components/PurchaseOrderTable.vue';
import TablePreviewDialog from '../components/TablePreviewDialog.vue';

const props = defineProps({ session: { type: Object, required: true } });

const orders = ref([]);
const loading = ref(false);
const error = ref('');
const status = ref('');
const keyword = ref('');

const detailVisible = ref(false);
const detail = ref(null);
const approving = ref(false);
const createVisible = ref(false);
const receiptVisible = ref(false);
const previewVisible = ref(false);
const previewSubtitle = computed(() => {
  const filters = [`状态：${status.value ? statusLabel(status.value) : '全部'}`];
  if (keyword.value) filters.push(`关键字：${keyword.value}`);
  return filters.join(' · ');
});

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

async function load() {
  loading.value = true;
  error.value = '';
  try {
    const data = await listPurchaseOrders(props.session.token, {
      status: status.value,
      keyword: keyword.value,
      limit: 100
    });
    orders.value = data.items || [];
  } catch (e) {
    error.value = e.message;
  } finally {
    loading.value = false;
  }
}

async function openDetail(id) {
  try {
    detail.value = await getPurchaseOrder(props.session.token, id);
    detailVisible.value = true;
  } catch (e) {
    ElMessage.error(e.message);
  }
}

async function approve() {
  approving.value = true;
  try {
    await postPoApprove(props.session.token, detail.value.head.id);
    ElMessage.success('已审批');
    await openDetail(detail.value.head.id);
    await load();
  } catch (e) {
    ElMessage.error(e.message);
  } finally {
    approving.value = false;
  }
}

function onReceiptCreated() {
  if (detail.value) openDetail(detail.value.head.id);
  load();
}

/** 先收起详情抽屉，否则模态遮罩会盖住右侧 Agent 停靠栏，用户看不到预填结果。 */
function askAgentFromDetail() {
  const poNo = detail.value?.head?.poNo;
  detailVisible.value = false;
  if (poNo) askAgent(poNo);
}

watch(() => bizNav.orderFocusTick, () => {
  const focusId = takeOrderFocus();
  if (focusId) openDetail(focusId);
});

watch(() => bizNav.orderCreateTick, () => {
  if (takeOrderCreate()) createVisible.value = true;
});

onMounted(async () => {
  await load();
  const focusId = takeOrderFocus();
  if (focusId) openDetail(focusId);
  if (takeOrderCreate()) createVisible.value = true;
});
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
