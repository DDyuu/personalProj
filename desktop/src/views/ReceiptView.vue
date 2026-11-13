<template>
  <div class="biz-page">
    <section class="panel">
      <div class="panel-head">
        <div>
          <p class="kicker">Goods receipt</p>
          <h3 class="panel-title">收货管理</h3>
          <p class="panel-sub">草稿收货单过账后才会增加库存与采购行已收数量。</p>
        </div>
        <div class="biz-toolbar">
          <el-select v-model="status" size="small" style="width: 140px" @change="load">
            <el-option label="全部状态" value="" />
            <el-option label="草稿" value="DRAFT" />
            <el-option label="已过账" value="POSTED" />
          </el-select>
          <el-input v-model="keyword" size="small" style="width: 220px"
                    placeholder="收货单 / 采购单 / 供应商" clearable @keyup.enter="load" />
          <el-button size="small" :loading="loading" @click="load">刷新</el-button>
          <el-button size="small" @click="previewVisible = true">全屏预览</el-button>
        </div>
      </div>

      <p v-if="error" class="error-text">{{ error }}</p>

      <ReceiptTable :rows="receipts" :loading="loading"
                    @row-click="(row) => openDetail(row.id)" />
      <div v-if="!loading && !receipts.length" class="empty-state">没有收货单</div>
    </section>

    <el-drawer v-model="detailVisible" size="600px" :title="detail?.head?.grnNo || '收货单详情'">
      <div v-if="detail" class="detail-body">
        <el-descriptions :column="2" border size="small">
          <el-descriptions-item label="采购单">{{ detail.head.poNo }}</el-descriptions-item>
          <el-descriptions-item label="供应商">{{ detail.head.supplierName }}</el-descriptions-item>
          <el-descriptions-item label="收货日期">{{ detail.head.receiptDate }}</el-descriptions-item>
          <el-descriptions-item label="仓库">{{ detail.head.warehouseName }}</el-descriptions-item>
          <el-descriptions-item label="状态">
            {{ detail.head.status === 'POSTED' ? '已过账' : '草稿' }}
          </el-descriptions-item>
          <el-descriptions-item label="收货金额">{{ money(detail.head.receivedAmount) }}</el-descriptions-item>
        </el-descriptions>

        <div class="biz-toolbar">
          <el-button v-if="detail.head.status === 'DRAFT'" type="primary" size="small"
                     :loading="posting" @click="post">过账</el-button>
          <el-button size="small" @click="askAgentFromDetail">问 Agent</el-button>
        </div>

        <el-table :data="detail.lines" size="small" border>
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
    </el-drawer>

    <!-- 全屏预览：占满整个窗口，主区窄时也能一次看全所有列 -->
    <TablePreviewDialog v-model="previewVisible" title="收货管理 · 全表预览"
                        :subtitle="previewSubtitle" :count="receipts.length">
      <ReceiptTable :rows="receipts" :loading="loading" :clickable="false"
                    max-height="calc(100vh - 230px)" />
    </TablePreviewDialog>
  </div>
</template>

<script setup>
import { computed, onMounted, ref } from 'vue';
import { ElMessage } from 'element-plus';
import { getReceipt, listReceipts, postGrn } from '../api';
import { askAgent } from '../workbenchState';
import ReceiptTable from '../components/ReceiptTable.vue';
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
const previewSubtitle = computed(() => {
  const label = status.value === 'DRAFT' ? '草稿'
    : status.value === 'POSTED' ? '已过账' : '全部';
  const filters = [`状态：${label}`];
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

async function post() {
  posting.value = true;
  try {
    await postGrn(props.session.token, detail.value.head.id);
    ElMessage.success('已过账，库存已更新');
    await openDetail(detail.value.head.id);
    await load();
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

onMounted(load);
</script>

<style scoped>
.detail-body {
  display: flex;
  flex-direction: column;
  gap: 14px;
}
</style>
