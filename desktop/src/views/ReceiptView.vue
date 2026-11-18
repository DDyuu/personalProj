<template>
  <div class="biz-page">
    <section class="panel grow">
      <div class="panel-head">
        <div>
          <p class="kicker">Goods receipt</p>
          <h3 class="panel-title">收货管理</h3>
          <p class="panel-sub">草稿收货单过账后才会增加库存与采购行已收数量。</p>
        </div>
        <div class="head-actions">
          <el-button size="small" :loading="loading" @click="load">刷新</el-button>
          <el-button size="small" @click="previewVisible = true">全屏预览</el-button>
        </div>
      </div>

      <div class="biz-toolbar">
        <el-select v-model="status" size="small" style="width: 140px" @change="load">
          <el-option label="全部状态" value="" />
          <el-option label="草稿" value="DRAFT" />
          <el-option label="已过账" value="POSTED" />
        </el-select>
        <el-input v-model="keyword" size="small" style="width: 220px"
                  placeholder="收货单 / 采购单 / 供应商" clearable @keyup.enter="load" />
      </div>

      <p v-if="error" class="error-text">{{ error }}</p>

      <ReceiptTable :rows="receipts" :loading="loading" fill
                    :pending-ids="pendingGrnIds"
                    @row-click="(row) => openDetail(row.id)" />
    </section>

    <el-drawer v-model="detailVisible" size="600px" modal-class="detail-backdrop"
               class="detail-drawer" :title="detail?.head?.grnNo || '收货单详情'">
      <ReceiptDetailInfo v-if="detail" :detail="detail">
        <template #actions>
          <div class="biz-toolbar">
            <el-tag v-if="detail.head.status === 'DRAFT' && pendingFor('grn', detail.head.id)"
                    type="warning" size="small">
              审批中 #{{ pendingFor('grn', detail.head.id)?.id }}
            </el-tag>
            <el-button v-else-if="detail.head.status === 'DRAFT'" type="primary" size="small"
                       :loading="posting" @click="postOrder(detail)">
              {{ canPost ? '过账' : '申请过账' }}
            </el-button>
            <el-button size="small" @click="askAgentFromDetail">问 Agent</el-button>
          </div>
        </template>
      </ReceiptDetailInfo>
    </el-drawer>

    <!-- 全屏预览：占满整个窗口，主区窄时也能一次看全所有列；点行浮层看详情 -->
    <TablePreviewDialog v-model="previewVisible" title="收货管理 · 全表预览"
                        :subtitle="previewSubtitle" :count="receipts.length">
      <ReceiptTable :rows="receipts" :loading="loading"
                    :pending-ids="pendingGrnIds"
                    @row-click="openPreviewDetail"
                    height="calc(100vh - 230px)" />
    </TablePreviewDialog>

    <!-- 预览详情抽屉：浮在全屏预览之上，与常规详情保持一致 -->
    <el-drawer v-model="previewDetailVisible" size="600px"
               modal-class="detail-backdrop"
               append-to-body :z-index="3000" class="detail-drawer"
               :title="previewDetail?.head?.grnNo || '收货单详情'">
      <ReceiptDetailInfo v-if="previewDetail" :detail="previewDetail">
        <template #actions>
          <div class="biz-toolbar">
            <el-tag v-if="previewDetail.head.status === 'DRAFT' && pendingFor('grn', previewDetail.head.id)"
                    type="warning" size="small">
              审批中 #{{ pendingFor('grn', previewDetail.head.id)?.id }}
            </el-tag>
            <el-button v-else-if="previewDetail.head.status === 'DRAFT'" type="primary" size="small"
                       :loading="posting" @click="postOrder(previewDetail)">
              {{ canPost ? '过账' : '申请过账' }}
            </el-button>
            <el-button size="small" @click="askAgentFromPreview">问 Agent</el-button>
          </div>
        </template>
      </ReceiptDetailInfo>
    </el-drawer>
  </div>
</template>

<script setup>
import { computed, onMounted, ref, watch } from 'vue';
import { ElMessage, ElMessageBox } from 'element-plus';
import { getReceipt, listReceipts, postGrn } from '../api';
import { submitApproval, usePendingApprovals } from '../approvalActions';
import { hasPermission } from '../permissions';
import { askAgent } from '../workbenchState';
import ReceiptTable from '../components/ReceiptTable.vue';
import ReceiptDetailInfo from '../components/ReceiptDetailInfo.vue';
import TablePreviewDialog from '../components/TablePreviewDialog.vue';

const props = defineProps({ session: { type: Object, required: true } });

const receipts = ref([]);
const loading = ref(false);
const error = ref('');
const status = ref('');
const keyword = ref('');

const detailVisible = ref(false);
const detail = ref(null);
const posting = ref(false);
const previewVisible = ref(false);
const previewDetailVisible = ref(false);
const previewDetail = ref(null);
const canPost = computed(() => hasPermission(props.session, 'grn.post'));
const { refreshPendingApprovals, pendingFor, pendingIdsOf } = usePendingApprovals(props.session);
const pendingGrnIds = computed(() => pendingIdsOf('grn'));
const previewSubtitle = computed(() => {
  const label = status.value === 'DRAFT' ? '草稿'
    : status.value === 'POSTED' ? '已过账' : '全部';
  const filters = [`状态：${label}`];
  if (keyword.value) filters.push(`关键字：${keyword.value}`);
  return filters.join(' · ');
});

async function load() {
  loading.value = true;
  error.value = '';
  try {
    const data = await listReceipts(props.session.token, {
      status: status.value,
      keyword: keyword.value,
      limit: 100
    });
    receipts.value = data.items || [];
  } catch (e) {
    error.value = e.message;
  } finally {
    loading.value = false;
  }
}

async function openDetail(id) {
  try {
    detail.value = await getReceipt(props.session.token, id);
    detailVisible.value = true;
  } catch (e) {
    ElMessage.error(e.message);
  }
}

/** 全屏预览内点行：用抽屉展示详情，浮在预览之上 */
async function openPreviewDetail(row) {
  try {
    previewDetail.value = await getReceipt(props.session.token, row.id);
    previewDetailVisible.value = true;
  } catch (e) {
    ElMessage.error(e.message);
  }
}

// 关闭全屏预览时一并收起预览详情抽屉
watch(previewVisible, (open) => {
  if (!open) {
    previewDetailVisible.value = false;
    previewDetail.value = null;
  }
});

/** 过账后刷新列表，并同步当前打开的常规抽屉 / 预览详情抽屉 */
async function postOrder(order) {
  if (!order) return;
  if (!canPost.value) {
    try {
      await ElMessageBox.confirm(
        '收货单过账需要管理员处理，提交后将进入管理中心待办。是否提交申请？',
        '申请过账',
        { confirmButtonText: '提交申请', cancelButtonText: '取消' }
      );
    } catch {
      return;
    }
    const created = await submitApproval(props.session.token, {
      permissionCode: 'grn.post',
      actionType: 'post_grn',
      targetType: 'grn',
      targetId: String(order.head.id)
    });
    if (created) await refreshPendingApprovals();
    return;
  }
  posting.value = true;
  try {
    await postGrn(props.session.token, order.head.id);
    ElMessage.success('已过账，库存已更新');
    await load();
    if (detailVisible.value && detail.value?.head?.id === order.head.id) {
      detail.value = await getReceipt(props.session.token, order.head.id);
    }
    if (previewDetail.value?.head?.id === order.head.id) {
      previewDetail.value = await getReceipt(props.session.token, order.head.id);
    }
  } catch (e) {
    ElMessage.error(e.message);
  } finally {
    posting.value = false;
  }
}

/** 先收起详情抽屉，否则模态遮罩会盖住右侧 Agent 停靠栏，用户看不到预填结果。 */
function askAgentFromDetail() {
  const grnNo = detail.value?.head?.grnNo;
  detailVisible.value = false;
  if (grnNo) askAgent(grnNo);
}

/** 预览里问 Agent：先关详情抽屉和预览，再切到右栏追踪并预填单号 */
function askAgentFromPreview() {
  const grnNo = previewDetail.value?.head?.grnNo;
  previewDetailVisible.value = false;
  previewVisible.value = false;
  if (grnNo) askAgent(grnNo);
}

onMounted(() => {
  load();
  refreshPendingApprovals();
});
</script>
