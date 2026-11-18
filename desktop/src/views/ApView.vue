<template>
  <div class="ap biz-page">
    <section class="panel">
      <div class="panel-head">
        <div class="step-head">
          <span class="step-no">01</span>
          <div>
            <p class="kicker">AP reconciliation</p>
            <h3 class="panel-title">应付发票 · 三单匹配</h3>
            <p class="panel-sub">采购行、收货记录与发票行逐行比对，阈值由确定性代码判定。</p>
          </div>
        </div>
        <div class="head-actions">
          <el-select v-model="status" size="small" style="width: 140px"
                     placeholder="全部状态" @change="loadInvoices">
            <el-option label="全部状态" value="" />
            <el-option v-for="s in statuses" :key="s" :label="statusLabel(s)" :value="s" />
          </el-select>
          <el-button size="small" :loading="loadingInvoices" @click="loadInvoices">刷新</el-button>
          <el-button type="primary" size="small" @click="openRegister">登记发票</el-button>
        </div>
      </div>

      <div class="metric-grid">
        <div class="metric">
          <span class="metric-label">发票总数</span>
          <strong class="metric-value">{{ invoiceSummary.total }}</strong>
          <span class="metric-note">当前筛选范围</span>
        </div>
        <div class="metric success">
          <span class="metric-label">已匹配</span>
          <strong class="metric-value">{{ invoiceSummary.matched }}</strong>
          <span class="metric-note">可直接放行</span>
        </div>
        <div class="metric">
          <span class="metric-label">价差</span>
          <strong class="metric-value">{{ invoiceSummary.variance }}</strong>
          <span class="metric-note">需复核后放行</span>
        </div>
        <div class="metric danger">
          <span class="metric-label">异常发票</span>
          <strong class="metric-value">{{ invoiceSummary.exception }}</strong>
          <span class="metric-note">价税合计 {{ money(invoiceSummary.amount) }}</span>
        </div>
      </div>

      <el-table v-loading="loadingInvoices" :data="invoices" size="small" border
                highlight-current-row row-key="id" max-height="360"
                @row-click="onRowClick">
        <el-table-column prop="invoiceNo" label="发票号" width="220"
                         show-overflow-tooltip />
        <el-table-column prop="supplierName" label="供应商" min-width="140" />
        <el-table-column prop="poNo" label="采购订单" width="150"
                         show-overflow-tooltip />
        <el-table-column prop="invoiceDate" label="开票日期" width="110" />
        <el-table-column label="价税合计" width="120" align="right">
          <template #default="{ row }">{{ money(row.amountTotal) }}</template>
        </el-table-column>
        <el-table-column label="状态" width="110">
          <template #default="{ row }">
            <el-tag :type="statusTagType(row.status)" size="small">
              {{ statusLabel(row.status) }}
            </el-tag>
          </template>
        </el-table-column>
        <el-table-column label="审批" width="90">
          <template #default="{ row }">
            <el-tag v-if="pendingInvoiceIds.includes(row.id)" type="warning" size="small">
              审批中
            </el-tag>
            <span v-else class="muted">—</span>
          </template>
        </el-table-column>
        <el-table-column label="匹配统计" min-width="190">
          <template #default="{ row }">{{ matchText(row) }}</template>
        </el-table-column>
      </el-table>
      <div v-if="!loadingInvoices && !invoices.length" class="empty-state">没有应付发票</div>
    </section>

    <section v-if="detail" v-loading="loadingDetail" class="panel detail-panel">
      <div class="panel-head">
        <div class="step-head">
          <span class="step-no">02</span>
          <div>
            <h3 class="panel-title">发票详情 · {{ detail.head.invoiceNo }}</h3>
            <p class="panel-sub">差异行会高亮；异常发票放行必须填写理由。</p>
          </div>
        </div>
        <div class="head-actions">
          <el-tag :type="statusTagType(detail.head.status)">
            {{ statusLabel(detail.head.status) }}
          </el-tag>
          <el-tag v-if="pendingFor('ap_invoice', detail.head.id)" type="warning" size="small">
            审批中 #{{ pendingFor('ap_invoice', detail.head.id)?.id }}
          </el-tag>
          <el-button v-else type="primary" size="small" :loading="approving"
                     :disabled="!canApprove" @click="approve">
            {{ canRelease ? '放行' : '申请放行' }}
          </el-button>
        </div>
      </div>

      <el-descriptions :column="4" border size="small">
        <el-descriptions-item label="发票号">{{ detail.head.invoiceNo }}</el-descriptions-item>
        <el-descriptions-item label="供应商">{{ detail.head.supplierName }}</el-descriptions-item>
        <el-descriptions-item label="采购订单">{{ detail.head.poNo }}</el-descriptions-item>
        <el-descriptions-item label="开票日期">{{ detail.head.invoiceDate }}</el-descriptions-item>
        <el-descriptions-item label="不含税金额">{{ money(detail.head.amountExclTax) }}</el-descriptions-item>
        <el-descriptions-item label="税额">{{ money(detail.head.taxAmount) }}</el-descriptions-item>
        <el-descriptions-item label="价税合计">{{ money(detail.head.amountTotal) }}</el-descriptions-item>
        <el-descriptions-item label="匹配统计">{{ matchText(detail.head) }}</el-descriptions-item>
        <el-descriptions-item label="放行人">{{ detail.head.approvedBy ?? '—' }}</el-descriptions-item>
        <el-descriptions-item label="放行时间">{{ detail.head.approvedAt ?? '—' }}</el-descriptions-item>
        <el-descriptions-item label="匹配说明" :span="2">
          {{ detail.head.matchNote || '—' }}
        </el-descriptions-item>
      </el-descriptions>

      <el-table :data="detail.lines" size="small" border max-height="320"
                :row-class-name="lineRowClass">
        <el-table-column prop="lineNo" label="#" width="50" />
        <el-table-column prop="materialCode" label="物料编码" width="110" />
        <el-table-column prop="materialName" label="物料名称" min-width="150" />
        <el-table-column label="数量" width="90" align="right">
          <template #default="{ row }">{{ num(row.qty) }}</template>
        </el-table-column>
        <el-table-column label="单价" width="100" align="right">
          <template #default="{ row }">{{ num(row.unitPrice) }}</template>
        </el-table-column>
        <el-table-column label="金额" width="110" align="right">
          <template #default="{ row }">{{ money(row.amount) }}</template>
        </el-table-column>
        <el-table-column label="价差%" width="90" align="right">
          <template #default="{ row }">{{ pct(row.priceDiffPct) }}</template>
        </el-table-column>
        <el-table-column label="数量差异" width="100" align="right">
          <template #default="{ row }">{{ num(row.qtyDiff) }}</template>
        </el-table-column>
        <el-table-column label="金额差异" width="110" align="right">
          <template #default="{ row }">{{ money(row.amountDiff) }}</template>
        </el-table-column>
        <el-table-column label="匹配状态" width="130">
          <template #default="{ row }">
            <el-tag :type="lineTagType(row.matchStatus)" size="small">
              {{ lineStatusLabel(row.matchStatus) }}
            </el-tag>
          </template>
        </el-table-column>
        <el-table-column prop="matchReason" label="原因" min-width="180">
          <template #default="{ row }">{{ row.matchReason || '—' }}</template>
        </el-table-column>
      </el-table>
    </section>

    <section class="panel">
      <div class="panel-head">
        <div class="step-head">
          <span class="step-no">03</span>
          <div>
            <h3 class="panel-title">暂估应付</h3>
            <p class="panel-sub">已收货未开票的采购行按期间生成暂估，结算后不再重复。</p>
          </div>
        </div>
        <div class="head-actions">
          <el-date-picker v-model="period" type="month" size="small"
                          value-format="YYYY-MM" placeholder="期间"
                          style="width: 140px" @change="loadAccruals" />
          <el-button size="small" :loading="loadingAccruals" @click="loadAccruals">查询</el-button>
          <el-tag v-if="pendingAccrual" type="warning" size="small">
            审批中 #{{ pendingAccrual.id }}
          </el-tag>
          <el-button v-else type="primary" size="small" :loading="generating"
                     @click="generateAccruals">
            {{ canGenerateAccrual ? '生成暂估' : '申请生成' }}
          </el-button>
        </div>
      </div>

      <el-alert v-if="generateSummary" type="success" :closable="false"
                :title="summaryText" />

      <div class="metric-grid">
        <div class="metric">
          <span class="metric-label">暂估条数</span>
          <strong class="metric-value">{{ accrualSummary.total }}</strong>
          <span class="metric-note">当前期间</span>
        </div>
        <div class="metric">
          <span class="metric-label">未结算</span>
          <strong class="metric-value">{{ accrualSummary.open }}</strong>
          <span class="metric-note">等待发票</span>
        </div>
        <div class="metric success">
          <span class="metric-label">已结算</span>
          <strong class="metric-value">{{ accrualSummary.settled }}</strong>
          <span class="metric-note">已完成匹配</span>
        </div>
        <div class="metric">
          <span class="metric-label">暂估金额</span>
          <strong class="metric-value">{{ money(accrualSummary.amount) }}</strong>
          <span class="metric-note">合计</span>
        </div>
      </div>

      <el-table v-loading="loadingAccruals" :data="accruals" size="small" border max-height="300">
        <el-table-column prop="period" label="期间" width="100" />
        <el-table-column prop="poNo" label="采购订单" width="140" />
        <el-table-column prop="supplierName" label="供应商" min-width="130" />
        <el-table-column label="物料" min-width="170">
          <template #default="{ row }">{{ row.materialCode }} {{ row.materialName }}</template>
        </el-table-column>
        <el-table-column label="数量" width="90" align="right">
          <template #default="{ row }">{{ num(row.qty) }}</template>
        </el-table-column>
        <el-table-column label="单价" width="100" align="right">
          <template #default="{ row }">{{ num(row.unitPrice) }}</template>
        </el-table-column>
        <el-table-column label="金额" width="110" align="right">
          <template #default="{ row }">{{ money(row.amount) }}</template>
        </el-table-column>
        <el-table-column label="状态" width="100">
          <template #default="{ row }">
            <el-tag :type="row.status === 'SETTLED' ? 'success' : 'warning'" size="small">
              {{ row.status === 'SETTLED' ? '已结算' : '未结算' }}
            </el-tag>
          </template>
        </el-table-column>
        <el-table-column label="结算发票" min-width="140">
          <template #default="{ row }">{{ row.settledInvoiceNo || '—' }}</template>
        </el-table-column>
      </el-table>
      <div v-if="!loadingAccruals && !accruals.length" class="empty-state">没有暂估记录</div>
    </section>

    <el-dialog v-model="registerVisible" title="登记应付发票" width="760px" append-to-body>
      <el-form ref="formRef" :model="form" :rules="formRules" label-width="110px" size="small">
        <el-form-item label="发票号" prop="invoiceNo">
          <el-input v-model="form.invoiceNo" placeholder="例如：INV-001" />
        </el-form-item>
        <el-form-item label="供应商ID" prop="supplierId">
          <el-input-number v-model="form.supplierId" :min="1" :precision="0"
                           controls-position="right" style="width: 180px" />
        </el-form-item>
        <el-form-item label="采购订单ID" prop="poId">
          <el-input-number v-model="form.poId" :min="1" :precision="0"
                           controls-position="right" style="width: 180px" />
        </el-form-item>
        <el-form-item label="开票日期" prop="invoiceDate">
          <el-date-picker v-model="form.invoiceDate" type="date"
                          value-format="YYYY-MM-DD" placeholder="选择日期"
                          style="width: 180px" />
        </el-form-item>
        <el-form-item label="不含税金额">
          <el-input-number v-model="form.amountExclTax" :min="0" :precision="2"
                           controls-position="right" style="width: 220px" />
          <span class="hint">留空则按明细行金额合计</span>
        </el-form-item>
        <el-form-item label="税额">
          <el-input-number v-model="form.taxAmount" :min="0" :precision="2"
                           controls-position="right" style="width: 220px" />
        </el-form-item>
      </el-form>

      <div class="lines">
        <div class="line-head">
          <h4>明细行</h4>
          <el-button size="small" @click="addLine">新增行</el-button>
        </div>
        <el-table :data="form.lines" size="small" border>
          <el-table-column label="PO行ID" width="130">
            <template #default="{ row }">
              <el-input-number v-model="row.poLineId" :min="1" :precision="0"
                               size="small" controls-position="right" />
            </template>
          </el-table-column>
          <el-table-column label="物料ID" width="130">
            <template #default="{ row }">
              <el-input-number v-model="row.materialId" :min="1" :precision="0"
                               size="small" controls-position="right" />
            </template>
          </el-table-column>
          <el-table-column label="数量" width="120">
            <template #default="{ row }">
              <el-input-number v-model="row.qty" :min="0" :precision="3"
                               size="small" controls-position="right" />
            </template>
          </el-table-column>
          <el-table-column label="单价" width="120">
            <template #default="{ row }">
              <el-input-number v-model="row.unitPrice" :min="0" :precision="4"
                               size="small" controls-position="right" />
            </template>
          </el-table-column>
          <el-table-column label="操作" width="80">
            <template #default="{ $index }">
              <el-button link type="danger" size="small"
                         :disabled="form.lines.length <= 1" @click="removeLine($index)">
                删除
              </el-button>
            </template>
          </el-table-column>
        </el-table>
      </div>

      <template #footer>
        <el-button @click="registerVisible = false">取消</el-button>
        <el-button type="primary" :loading="submitting" @click="submitRegister">确定</el-button>
      </template>
    </el-dialog>
  </div>
</template>

<script setup>
import { computed, onMounted, reactive, ref, watch } from 'vue';
import { ElMessage, ElMessageBox } from 'element-plus';
import {
  approveApInvoice, generateApAccruals, getApInvoice, listApAccruals,
  listApInvoices, registerApInvoice
} from '../api';
import { submitApproval, usePendingApprovals } from '../approvalActions';
import { hasPermission } from '../permissions';
import { bizNav, takeInvoiceFocus } from '../workbenchState';

const props = defineProps({ session: { type: Object, required: true } });

const statuses = ['MATCHED', 'VARIANCE', 'EXCEPTION', 'APPROVED'];

const status = ref('');
const invoices = ref([]);
const loadingInvoices = ref(false);
const detail = ref(null);
const loadingDetail = ref(false);
const approving = ref(false);

const period = ref(currentPeriod());
const accruals = ref([]);
const loadingAccruals = ref(false);
const generating = ref(false);
const generateSummary = ref(null);
const canRelease = computed(() => hasPermission(props.session, 'ap.invoice.release'));
const canGenerateAccrual = computed(() => hasPermission(props.session, 'ap.accrual.generate'));
const { refreshPendingApprovals, pendingFor, pendingIdsOf } = usePendingApprovals(props.session);
const pendingInvoiceIds = computed(() => pendingIdsOf('ap_invoice'));
const pendingAccrual = computed(() => pendingFor('ap_accrual', period.value));

const registerVisible = ref(false);
const submitting = ref(false);
const formRef = ref(null);

const invoiceSummary = computed(() => {
  const rows = invoices.value || [];
  return {
    total: rows.length,
    matched: rows.filter((row) => row.status === 'MATCHED').length,
    variance: rows.filter((row) => row.status === 'VARIANCE').length,
    exception: rows.filter((row) => row.status === 'EXCEPTION').length,
    amount: rows.reduce((sum, row) => sum + Number(row.amountTotal || 0), 0)
  };
});

const accrualSummary = computed(() => {
  const rows = accruals.value || [];
  return {
    total: rows.length,
    open: rows.filter((row) => row.status === 'OPEN').length,
    settled: rows.filter((row) => row.status === 'SETTLED').length,
    amount: rows.reduce((sum, row) => sum + Number(row.amount || 0), 0)
  };
});

function blankLine() {
  return { poLineId: null, materialId: null, qty: 1, unitPrice: 0 };
}

const form = reactive({
  invoiceNo: '',
  supplierId: null,
  poId: null,
  invoiceDate: '',
  amountExclTax: null,
  taxAmount: null,
  lines: [blankLine()]
});

const formRules = {
  invoiceNo: [{ required: true, message: '请填写发票号', trigger: 'blur' }],
  supplierId: [{ required: true, message: '请填写供应商ID', trigger: 'change' }],
  poId: [{ required: true, message: '请填写采购订单ID', trigger: 'change' }],
  invoiceDate: [{ required: true, message: '请选择开票日期', trigger: 'change' }]
};

const canApprove = computed(() => {
  const s = detail.value?.head?.status;
  return s === 'VARIANCE' || s === 'EXCEPTION';
});

const summaryText = computed(() => {
  const s = generateSummary.value;
  if (!s) return '';
  return `期间 ${s.period}：新增 ${s.created}，更新 ${s.updated}，`
    + `跳过已结算 ${s.skippedSettled}，合计金额 ${money(s.totalAmount)}`;
});

onMounted(async () => {
  await Promise.all([loadInvoices(), loadAccruals(), refreshPendingApprovals()]);
  openFocusedInvoice();
});

function currentPeriod() {
  const now = new Date();
  return `${now.getFullYear()}-${String(now.getMonth() + 1).padStart(2, '0')}`;
}

function money(value) {
  if (value == null || value === '') return '—';
  return Number(value).toFixed(2);
}

function num(value) {
  if (value == null || value === '') return '—';
  return String(Number(value));
}

function pct(value) {
  if (value == null || value === '') return '—';
  return `${Number(value).toFixed(2)}%`;
}

function statusLabel(s) {
  if (s === 'MATCHED') return '已匹配';
  if (s === 'VARIANCE') return '有价差';
  if (s === 'EXCEPTION') return '异常';
  if (s === 'APPROVED') return '已放行';
  return s || '—';
}

function lineStatusLabel(s) {
  if (s === 'MATCHED') return '已匹配';
  if (s === 'PRICE_VARIANCE') return '价格差异';
  if (s === 'NO_PO_LINE') return '缺采购行';
  if (s === 'NO_RECEIPT') return '缺收货';
  if (s === 'QTY_OVER') return '数量超收';
  return s || '—';
}

function statusTagType(s) {
  if (s === 'MATCHED') return 'success';
  if (s === 'VARIANCE') return 'warning';
  if (s === 'EXCEPTION') return 'danger';
  if (s === 'APPROVED') return 'info';
  return '';
}

function lineTagType(s) {
  if (s === 'MATCHED') return 'success';
  if (s === 'PRICE_VARIANCE') return 'warning';
  return 'danger';
}

function lineRowClass({ row }) {
  if (row.matchStatus === 'PRICE_VARIANCE') return 'row-warning';
  if (['NO_PO_LINE', 'NO_RECEIPT', 'QTY_OVER'].includes(row.matchStatus)) return 'row-danger';
  return '';
}

function matchText(row) {
  return `匹配 ${row.matchedCount ?? 0} / 价差 ${row.varianceCount ?? 0} / 异常 ${row.exceptionCount ?? 0}`;
}

async function loadInvoices() {
  loadingInvoices.value = true;
  try {
    invoices.value = await listApInvoices(props.session.token, status.value);
  } catch (e) {
    ElMessage.error(e.message);
  } finally {
    loadingInvoices.value = false;
  }
}

function onRowClick(row) {
  loadDetail(row.id);
}

async function loadDetail(id) {
  loadingDetail.value = true;
  try {
    detail.value = await getApInvoice(props.session.token, id);
  } catch (e) {
    ElMessage.error(e.message);
  } finally {
    loadingDetail.value = false;
  }
}

/** 消费来自工作台的发票焦点意图，清空状态筛选后打开详情。 */
function openFocusedInvoice() {
  const id = takeInvoiceFocus();
  if (!id) return;
  status.value = '';
  loadInvoices().then(() => loadDetail(id));
}

watch(() => bizNav.invoiceFocusTick, openFocusedInvoice);

async function approve() {
  const head = detail.value?.head;
  if (!head) return;
  const required = head.status === 'EXCEPTION';
  let reason = '';
  try {
    const { value } = await ElMessageBox.prompt(
      required ? '存在阻断差异，放行必须填写理由' : '放行理由（可选）',
      canRelease.value ? `放行发票 ${head.invoiceNo}` : `申请放行 ${head.invoiceNo}`,
      {
        inputPlaceholder: required ? '例如：供应商已提供价格确认函' : '可选',
        inputValidator: (v) => !required || (v && v.trim().length > 0) || '存在阻断差异，必须填写理由'
      }
    );
    reason = (value || '').trim();
  } catch (e) {
    if (e !== 'cancel' && e !== 'close') ElMessage.error(e.message || '放行失败');
    return;
  }

  if (!canRelease.value) {
    const created = await submitApproval(props.session.token, {
      permissionCode: 'ap.invoice.release',
      actionType: 'release_invoice',
      targetType: 'ap_invoice',
      targetId: String(head.id),
      payload: { reason },
      reason
    });
    if (created) await refreshPendingApprovals();
    return;
  }

  approving.value = true;
  try {
    await approveApInvoice(props.session.token, head.id, reason);
    ElMessage.success('已放行');
    await loadInvoices();
    await loadDetail(head.id);
  } catch (e) {
    ElMessage.error(e.message);
  } finally {
    approving.value = false;
  }
}

function openRegister() {
  resetForm();
  registerVisible.value = true;
}

function resetForm() {
  form.invoiceNo = '';
  form.supplierId = null;
  form.poId = null;
  form.invoiceDate = '';
  form.amountExclTax = null;
  form.taxAmount = null;
  form.lines = [blankLine()];
  formRef.value?.clearValidate();
}

function addLine() {
  form.lines.push(blankLine());
}

function removeLine(index) {
  if (form.lines.length <= 1) return;
  form.lines.splice(index, 1);
}

async function submitRegister() {
  try {
    await formRef.value.validate();
  } catch {
    return;
  }
  for (let i = 0; i < form.lines.length; i++) {
    const line = form.lines[i];
    if (!line.materialId || line.materialId <= 0) {
      ElMessage.error(`第 ${i + 1} 行请填写物料ID`);
      return;
    }
    if (line.qty == null || Number(line.qty) <= 0) {
      ElMessage.error(`第 ${i + 1} 行数量必须大于 0`);
      return;
    }
    if (line.unitPrice == null || Number(line.unitPrice) < 0) {
      ElMessage.error(`第 ${i + 1} 行单价不能为负`);
      return;
    }
  }

  const payload = {
    invoiceNo: form.invoiceNo.trim(),
    supplierId: Number(form.supplierId),
    poId: Number(form.poId),
    invoiceDate: form.invoiceDate,
    amountExclTax: form.amountExclTax == null ? null : Number(form.amountExclTax),
    taxAmount: form.taxAmount == null ? null : Number(form.taxAmount),
    lines: form.lines.map((line) => ({
      poLineId: line.poLineId == null ? null : Number(line.poLineId),
      materialId: Number(line.materialId),
      qty: Number(line.qty),
      unitPrice: Number(line.unitPrice)
    }))
  };

  submitting.value = true;
  try {
    const result = await registerApInvoice(props.session.token, payload);
    registerVisible.value = false;
    ElMessage.success(`已登记发票 ${result.head.invoiceNo}`);
    await loadInvoices();
    await loadDetail(result.head.id);
  } catch (e) {
    ElMessage.error(e.message);
  } finally {
    submitting.value = false;
  }
}

async function loadAccruals() {
  loadingAccruals.value = true;
  try {
    accruals.value = await listApAccruals(props.session.token, period.value);
  } catch (e) {
    ElMessage.error(e.message);
  } finally {
    loadingAccruals.value = false;
  }
}

async function generateAccruals() {
  if (!period.value) {
    ElMessage.error('请选择暂估期间');
    return;
  }
  if (!canGenerateAccrual.value) {
    try {
      await ElMessageBox.confirm(
        `生成 ${period.value} 暂估需要管理员审批，提交后由管理员执行。是否提交申请？`,
        '申请生成暂估',
        { confirmButtonText: '提交申请', cancelButtonText: '取消' }
      );
    } catch {
      return;
    }
    const created = await submitApproval(props.session.token, {
      permissionCode: 'ap.accrual.generate',
      actionType: 'generate_accrual',
      targetType: 'ap_accrual',
      targetId: period.value,
      payload: { period: period.value }
    });
    if (created) await refreshPendingApprovals();
    return;
  }
  generating.value = true;
  try {
    generateSummary.value = await generateApAccruals(props.session.token, period.value);
    ElMessage.success('暂估已生成');
    await loadAccruals();
  } catch (e) {
    ElMessage.error(e.message);
  } finally {
    generating.value = false;
  }
}
</script>

<style scoped>
.ap {
  height: 100%;
  overflow: auto;
}

.head-actions {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: 8px;
  justify-content: flex-end;
}

.detail-panel {
  animation: rise-in 320ms cubic-bezier(0.22, 1, 0.36, 1) both;
}

.lines {
  display: flex;
  flex-direction: column;
  gap: 8px;
  margin-top: 8px;
}

.line-head {
  display: flex;
  justify-content: space-between;
  align-items: center;
}

.line-head h4 {
  margin: 0;
  font-size: 15px;
}

.hint {
  margin-left: 8px;
  color: var(--muted);
  font-size: 11.5px;
}

:deep(.row-warning) {
  background: rgba(168, 115, 31, 0.08);
}

:deep(.row-danger) {
  background: rgba(163, 58, 43, 0.075);
}

@media (max-width: 900px) {
  .ap {
    padding: 20px 18px 40px;
  }

  .panel-head {
    flex-direction: column;
  }

  .head-actions {
    justify-content: flex-start;
  }
}
</style>
