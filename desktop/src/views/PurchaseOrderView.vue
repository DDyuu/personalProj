<template>
  <div class="biz-page">
    <section class="panel grow">
      <div class="panel-head">
        <div>
          <p class="kicker">Purchase order</p>
          <h3 class="panel-title">采购订单</h3>
          <p class="panel-sub">人工新建的单据从草稿开始，审批后才允许生成收货单。</p>
        </div>
        <div class="head-actions">
          <el-button size="small" :loading="loading" @click="load">刷新</el-button>
          <el-button type="primary" size="small" @click="createVisible = true">新建采购单</el-button>
          <el-button size="small" @click="previewVisible = true">全屏预览</el-button>
        </div>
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
      </div>

      <p v-if="error" class="error-text">{{ error }}</p>

      <PurchaseOrderTable :rows="orders" :loading="loading" fill
                          :pending-ids="pendingPoIds"
                          @row-click="(row) => openDetail(row.id)" />
    </section>

    <el-drawer v-model="detailVisible" size="620px" modal-class="detail-backdrop"
               class="detail-drawer" :title="detail?.head?.poNo || '采购单详情'">
      <PurchaseOrderDetailInfo v-if="detail" :detail="detail"
                               @preview-lines="linePreviewVisible = true">
        <template #actions>
          <div class="biz-toolbar">
            <el-tag v-if="detail.head.status === 'DRAFT' && pendingFor('po', detail.head.id)"
                    type="warning" size="small">
              审批中 #{{ pendingFor('po', detail.head.id)?.id }}
            </el-tag>
            <el-button v-else-if="detail.head.status === 'DRAFT'" type="primary" size="small"
                       :loading="approving" @click="approveOrder(detail)">
              {{ canApprove ? '审批' : '申请审批' }}
            </el-button>
            <el-button v-if="detail.head.status === 'APPROVED'" size="small"
                       @click="openReceiptDialog(detail)">生成收货单</el-button>
            <el-button size="small" @click="askAgentFromDetail">问 Agent</el-button>
          </div>
        </template>
      </PurchaseOrderDetailInfo>
    </el-drawer>

    <CreatePurchaseOrderDialog v-model="createVisible" :session="session" @created="load" />
    <CreateReceiptDialog v-model="receiptVisible" :session="session"
                         :po-detail="receiptTarget" @created="onReceiptCreated" />

    <!-- 采购明细全屏：抽屉宽度有限，行项目需要更宽的查看区域 -->
    <TablePreviewDialog v-model="linePreviewVisible" title="采购明细 · 全表预览"
                        :subtitle="detailSubtitle" :count="detail?.lines?.length || 0">
      <PurchaseOrderLineTable :rows="detail?.lines || []"
                              max-height="calc(100vh - 230px)" />
    </TablePreviewDialog>

    <!-- 全屏预览：点行在右侧看详情，不关闭预览 -->
    <TablePreviewDialog v-model="previewVisible" title="采购订单 · 全表预览"
                        :subtitle="previewSubtitle" :count="orders.length">
      <PurchaseOrderTable :rows="orders" :loading="loading"
                          :pending-ids="pendingPoIds"
                          @row-click="openPreviewDetail"
                          height="calc(100vh - 230px)" />
    </TablePreviewDialog>

    <!-- 预览详情抽屉：浮在全屏预览之上，与常规详情保持一致 -->
    <el-drawer v-model="previewDetailVisible" size="620px"
               modal-class="detail-backdrop"
               append-to-body :z-index="3000" class="detail-drawer"
               :title="previewDetail?.head?.poNo || '采购单详情'">
      <PurchaseOrderDetailInfo v-if="previewDetail" :detail="previewDetail"
                               :show-line-preview="false">
        <template #actions>
          <div class="biz-toolbar">
            <el-tag v-if="previewDetail.head.status === 'DRAFT' && pendingFor('po', previewDetail.head.id)"
                    type="warning" size="small">
              审批中 #{{ pendingFor('po', previewDetail.head.id)?.id }}
            </el-tag>
            <el-button v-else-if="previewDetail.head.status === 'DRAFT'" type="primary"
                       size="small" :loading="approving"
                       @click="approveOrder(previewDetail)">
              {{ canApprove ? '审批' : '申请审批' }}
            </el-button>
            <el-button v-if="previewDetail.head.status === 'APPROVED'" size="small"
                       @click="openReceiptDialog(previewDetail)">生成收货单</el-button>
            <el-button size="small" @click="askAgentFromPreview">问 Agent</el-button>
          </div>
        </template>
      </PurchaseOrderDetailInfo>
    </el-drawer>
  </div>
</template>

<script setup>
import { computed, onMounted, ref, watch } from 'vue';
import { ElMessage, ElMessageBox } from 'element-plus';
import {
  getPurchaseOrder, listPurchaseOrders, postPoApprove
} from '../api';
import { submitApproval, usePendingApprovals } from '../approvalActions';
import { hasPermission } from '../permissions';
import { askAgent, bizNav, takeOrderCreate, takeOrderFocus } from '../workbenchState';
import CreatePurchaseOrderDialog from '../components/CreatePurchaseOrderDialog.vue';
import CreateReceiptDialog from '../components/CreateReceiptDialog.vue';
import PurchaseOrderTable from '../components/PurchaseOrderTable.vue';
import PurchaseOrderDetailInfo from '../components/PurchaseOrderDetailInfo.vue';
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
const receiptTarget = ref(null);
const previewVisible = ref(false);
const previewDetailVisible = ref(false);
const previewDetail = ref(null);
const canApprove = computed(() => hasPermission(props.session, 'po.approve'));
const { refreshPendingApprovals, pendingFor, pendingIdsOf } = usePendingApprovals(props.session);
const pendingPoIds = computed(() => pendingIdsOf('po'));
const linePreviewVisible = ref(false);
const detailSubtitle = computed(() => (
  detail.value
    ? `采购单 ${detail.value.head.poNo} · ${detail.value.head.supplierName}`
    : ''
));
const previewSubtitle = computed(() => {
  const filters = [`状态：${status.value ? statusLabel(status.value) : '全部'}`];
  if (keyword.value) filters.push(`关键字：${keyword.value}`);
  return filters.join(' · ');
});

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

/** 全屏预览内点行：用抽屉展示详情，浮在预览之上 */
async function openPreviewDetail(row) {
  try {
    previewDetail.value = await getPurchaseOrder(props.session.token, row.id);
    previewDetailVisible.value = true;
  } catch (e) {
    ElMessage.error(e.message);
  }
}

watch(previewVisible, (open) => {
  if (!open) {
    previewDetailVisible.value = false;
    previewDetail.value = null;
  }
});

async function approveOrder(order) {
  if (!order) return;
  if (!canApprove.value) {
    try {
      await ElMessageBox.confirm(
        '采购单审批需要管理员处理，提交后将进入管理中心待办。是否提交申请？',
        '申请审批',
        { confirmButtonText: '提交申请', cancelButtonText: '取消' }
      );
    } catch {
      return;
    }
    const created = await submitApproval(props.session.token, {
      permissionCode: 'po.approve',
      actionType: 'approve_po',
      targetType: 'po',
      targetId: String(order.head.id)
    });
    if (created) await refreshPendingApprovals();
    return;
  }
  approving.value = true;
  try {
    await postPoApprove(props.session.token, order.head.id);
    ElMessage.success('已审批');
    await load();
    if (detailVisible.value && detail.value?.head?.id === order.head.id) {
      detail.value = await getPurchaseOrder(props.session.token, order.head.id);
    }
    if (previewDetail.value?.head?.id === order.head.id) {
      previewDetail.value = await getPurchaseOrder(props.session.token, order.head.id);
    }
  } catch (e) {
    ElMessage.error(e.message);
  } finally {
    approving.value = false;
  }
}

/** 抽屉与全屏预览共用同一个生成收货单弹窗 */
function openReceiptDialog(order) {
  if (!order) return;
  receiptTarget.value = order;
  receiptVisible.value = true;
}

async function onReceiptCreated() {
  await load();
  if (detailVisible.value && detail.value) {
    detail.value = await getPurchaseOrder(props.session.token, detail.value.head.id);
  }
  if (previewDetail.value) {
    previewDetail.value = await getPurchaseOrder(
      props.session.token, previewDetail.value.head.id);
  }
}

/** 先收起详情抽屉，否则模态遮罩会盖住右侧 Agent 停靠栏，用户看不到预填结果。 */
function askAgentFromDetail() {
  const poNo = detail.value?.head?.poNo;
  detailVisible.value = false;
  if (poNo) askAgent(poNo);
}

/** 预览里问 Agent：先关详情抽屉和预览，再切到右栏追踪并预填单号 */
function askAgentFromPreview() {
  const poNo = previewDetail.value?.head?.poNo;
  previewDetailVisible.value = false;
  previewVisible.value = false;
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
  await Promise.all([load(), refreshPendingApprovals()]);
  const focusId = takeOrderFocus();
  if (focusId) openDetail(focusId);
  if (takeOrderCreate()) createVisible.value = true;
});
</script>
