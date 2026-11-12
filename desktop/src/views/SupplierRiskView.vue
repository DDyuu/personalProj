<template>
  <div class="supplier-risk page">
    <section class="panel">
      <div class="panel-head">
        <div class="step-head">
          <span class="step-no">01</span>
          <div>
            <h3 class="panel-title">供应商风险复核</h3>
            <p class="panel-sub">
              基于交期、收货价差、发票差异的横向复核；报告只给建议，不会自动下单或付款。
            </p>
          </div>
        </div>
        <div class="controls">
          <el-select v-if="!permissionDenied" v-model="days" style="width: 130px"
                     @change="loadSuppliers">
            <el-option label="近 90 天" :value="90" />
            <el-option label="近 180 天" :value="180" />
            <el-option label="近 365 天" :value="365" />
          </el-select>
          <el-checkbox v-if="!permissionDenied" v-model="forceReview">强制重跑</el-checkbox>
          <el-button v-if="!permissionDenied" :loading="batchReviewing" @click="batchReview">
            批量复核高风险
          </el-button>
          <el-button :loading="loading" @click="loadAll">刷新</el-button>
        </div>
      </div>

      <el-alert v-if="error" type="error" :title="error" :closable="false" />

      <div v-if="permissionDenied" class="permission">
        <span class="permission-mark">!</span>
        <div>
          <h4>需要全部数据权限</h4>
          <p>
            供应商横向复核会跨部门聚合交期、价差与发票差异，因此列表与手动复核仅对全量数据权限开放。
            你仍可以查看下面与自己相关的历史报告。
          </p>
        </div>
      </div>

      <template v-else>
        <div class="metric-grid">
          <div class="metric">
            <span class="metric-label">供应商</span>
            <strong class="metric-value">{{ summary.total }}</strong>
            <span class="metric-note">当前周期有采购记录</span>
          </div>
          <div class="metric danger">
            <span class="metric-label">高危</span>
            <strong class="metric-value">{{ summary.critical }}</strong>
            <span class="metric-note">建议优先复核</span>
          </div>
          <div class="metric">
            <span class="metric-label">关注</span>
            <strong class="metric-value">{{ summary.warn }}</strong>
            <span class="metric-note">需要持续跟踪</span>
          </div>
          <div class="metric">
            <span class="metric-label">采购金额</span>
            <strong class="metric-value">{{ money(summary.amount) }}</strong>
            <span class="metric-note">当前筛选范围</span>
          </div>
        </div>

        <el-table :data="suppliers" size="small" border v-loading="loading">
          <el-table-column label="供应商" min-width="190">
            <template #default="{ row }">
              <div class="supplier">{{ row.supplierName }}</div>
              <div class="code mono">{{ row.supplierCode }}</div>
            </template>
          </el-table-column>
          <el-table-column label="及时率" width="140">
            <template #default="{ row }">
              <div class="rate">
                <span>{{ row.onTimeRate == null ? '—' : `${(row.onTimeRate * 100).toFixed(1)}%` }}</span>
                <i v-if="row.onTimeRate != null">
                  <b :style="{ width: `${Math.max(0, Math.min(100, row.onTimeRate * 100))}%` }"></b>
                </i>
              </div>
            </template>
          </el-table-column>
          <el-table-column label="逾期" width="130">
            <template #default="{ row }">
              {{ row.lateCount }} 张 / 最长 {{ row.maxOverdueDays }} 天
            </template>
          </el-table-column>
          <el-table-column label="价格偏差" width="140">
            <template #default="{ row }">
              {{ row.priceVarCount }} 笔 / 最高 {{ Number(row.maxPriceDev || 0).toFixed(1) }}%
            </template>
          </el-table-column>
          <el-table-column label="发票差异" width="120">
            <template #default="{ row }">
              {{ row.invoiceVarCount }} 张
              <span v-if="row.invoiceExceptionCount" class="danger-text">
                （异常 {{ row.invoiceExceptionCount }}）
              </span>
            </template>
          </el-table-column>
          <el-table-column label="采购金额" width="130" align="right">
            <template #default="{ row }">{{ money(row.totalAmount) }}</template>
          </el-table-column>
          <el-table-column label="风险" width="140">
            <template #default="{ row }">
              <div class="risk-cell">
                <div class="risk-score">
                  <span>{{ row.riskScore }}</span>
                  <i><b :style="{ width: riskWidth(row.riskScore) }"></b></i>
                </div>
                <el-tag :type="tagType(row.riskLevel)" size="small">
                  {{ riskLabel(row.riskLevel) }}
                </el-tag>
              </div>
            </template>
          </el-table-column>
          <el-table-column label="操作" width="100" fixed="right">
            <template #default="{ row }">
              <el-button size="small" type="primary"
                         :loading="reviewing === row.supplierCode"
                         @click="review(row)">复核</el-button>
            </template>
          </el-table-column>
        </el-table>
        <div v-if="!loading && !suppliers.length" class="empty-state">没有可复核的供应商</div>
      </template>
    </section>

    <section v-if="currentReport" class="panel report-panel">
      <div class="panel-head">
        <div>
          <p class="kicker">Review report</p>
          <h3 class="panel-title">复核报告</h3>
        </div>
        <div class="head-actions">
          <el-button size="small" :loading="reviewing === currentReport.aggregateId"
                     @click="review({ supplierCode: currentReport.aggregateId }, true)">
            强制重跑
          </el-button>
          <el-tag :type="tagType(currentReport.severity)" size="large">
            {{ riskLabel(currentReport.severity) }}
          </el-tag>
        </div>
      </div>

      <el-descriptions :column="3" border size="small">
        <el-descriptions-item label="供应商">
          <span class="mono">{{ currentReport.aggregateId }}</span>
        </el-descriptions-item>
        <el-descriptions-item label="规则">{{ currentReport.ruleCode }}</el-descriptions-item>
        <el-descriptions-item label="生成时间">{{ formatTime(currentReport.createdAt) }}</el-descriptions-item>
      </el-descriptions>

      <div class="finding">{{ currentReport.finding }}</div>

      <div class="block">
        <div class="block-head">
          <h4>证据</h4>
          <span>{{ (currentReport.evidence || []).length }} 条</span>
        </div>
        <div v-for="(item, index) in currentReport.evidence || []" :key="index" class="evidence">
          <el-tag size="small" effect="plain">{{ evidenceLabel(item.type) }}</el-tag>
          <span class="ref mono">{{ item.ref }}</span>
          <span class="note">{{ item.note }}</span>
        </div>
        <div v-if="!(currentReport.evidence || []).length" class="empty-state">没有证据记录</div>
      </div>

      <div class="block">
        <div class="block-head">
          <h4>原因假设</h4>
          <span>{{ (currentReport.hypotheses || []).length }} 条</span>
        </div>
        <div v-for="(item, index) in currentReport.hypotheses || []" :key="index" class="hypo">
          <span class="hypo-text">{{ item.cause }}</span>
          <el-progress :percentage="Math.round((item.confidence || 0) * 100)"
                       :stroke-width="6" style="width: 180px" />
        </div>
      </div>

      <el-alert v-if="currentReport.suggestedAction" type="warning" :closable="false"
                :title="`建议动作：${currentReport.suggestedAction}`" />
    </section>

    <section class="panel">
      <div class="panel-head">
        <div class="step-head">
          <span class="step-no">02</span>
          <div>
            <h3 class="panel-title">历史复核报告</h3>
            <p class="panel-sub">点击任意一行查看报告详情。</p>
          </div>
        </div>
        <el-button size="small" :loading="loadingReports" @click="loadReports">刷新</el-button>
      </div>

      <el-table :data="reports" size="small" border @row-click="showReport">
        <el-table-column prop="id" label="ID" width="70" />
        <el-table-column prop="aggregateId" label="供应商" width="140" />
        <el-table-column label="等级" width="100">
          <template #default="{ row }">
            <el-tag :type="tagType(row.severity)" size="small">
              {{ riskLabel(row.severity) }}
            </el-tag>
          </template>
        </el-table-column>
        <el-table-column prop="finding" label="结论" min-width="320" show-overflow-tooltip />
        <el-table-column label="时间" width="190">
          <template #default="{ row }">{{ formatTime(row.createdAt) }}</template>
        </el-table-column>
      </el-table>
      <div v-if="!loadingReports && !reports.length" class="empty-state">还没有复核报告</div>
    </section>
  </div>
</template>

<script setup>
import { computed, onMounted, ref } from 'vue';
import { ElMessage } from 'element-plus';
import {
  listSupplierRisk, listSupplierRiskReports, reviewHighRiskSuppliers,
  reviewSupplierRisk
} from '../api';

const props = defineProps({ session: { type: Object, required: true } });

const days = ref(180);
const suppliers = ref([]);
const reports = ref([]);
const currentReport = ref(null);
const loading = ref(false);
const loadingReports = ref(false);
const reviewing = ref('');
const batchReviewing = ref(false);
const forceReview = ref(false);
const permissionDenied = ref(false);
const error = ref('');

const summary = computed(() => {
  const rows = suppliers.value || [];
  return {
    total: rows.length,
    critical: rows.filter((row) => row.riskLevel === 'critical').length,
    warn: rows.filter((row) => row.riskLevel === 'warn').length,
    amount: rows.reduce((sum, row) => sum + Number(row.totalAmount || 0), 0)
  };
});

onMounted(loadAll);

async function loadAll() {
  await Promise.all([loadSuppliers(), loadReports()]);
}

async function loadSuppliers() {
  loading.value = true;
  error.value = '';
  try {
    const data = await listSupplierRisk(props.session.token, days.value);
    suppliers.value = data.suppliers || [];
    permissionDenied.value = false;
  } catch (e) {
    if (e.status === 403) {
      permissionDenied.value = true;
      suppliers.value = [];
    } else {
      error.value = e.message;
    }
  } finally {
    loading.value = false;
  }
}

async function loadReports() {
  loadingReports.value = true;
  try {
    const data = await listSupplierRiskReports(props.session.token);
    reports.value = data.reports || [];
  } catch (e) {
    if (!error.value) error.value = e.message;
  } finally {
    loadingReports.value = false;
  }
}

async function review(row, force = forceReview.value) {
  reviewing.value = row.supplierCode;
  error.value = '';
  try {
    const data = await reviewSupplierRisk(
      props.session.token, row.supplierCode, days.value, force);
    currentReport.value = data.report;
    ElMessage.success(data.reused ? '已返回当日复核报告' : '复核完成');
    await loadReports();
  } catch (e) {
    error.value = e.message;
  } finally {
    reviewing.value = '';
  }
}

async function batchReview() {
  batchReviewing.value = true;
  error.value = '';
  try {
    const data = await reviewHighRiskSuppliers(
      props.session.token, days.value, 'critical', 5, forceReview.value);
    ElMessage.success(`批量复核完成：成功 ${data.reviewed}，失败 ${data.failed}`);
    await loadAll();
  } catch (e) {
    error.value = e.message;
  } finally {
    batchReviewing.value = false;
  }
}

function showReport(row) {
  currentReport.value = row;
}

function riskLabel(level) {
  if (level === 'critical') return '高危';
  if (level === 'warn') return '关注';
  if (level === 'info') return '正常';
  return level || '—';
}

function evidenceLabel(type) {
  if (type === 'query') return '查询';
  if (type === 'policy') return '制度';
  if (type === 'event') return '事件';
  return type || '证据';
}

function riskWidth(score) {
  return `${Math.max(0, Math.min(100, Number(score || 0)))}%`;
}

function tagType(level) {
  if (level === 'critical') return 'danger';
  if (level === 'warn') return 'warning';
  return 'success';
}

function money(value) {
  if (value == null) return '—';
  return `¥${Number(value).toLocaleString('zh-CN', { maximumFractionDigits: 2 })}`;
}

function formatTime(value) {
  if (!value) return '—';
  const date = new Date(value);
  if (Number.isNaN(date.getTime())) return String(value);
  return date.toLocaleString('zh-CN', { hour12: false });
}
</script>

<style scoped>
.supplier-risk {
  height: 100%;
  overflow: auto;
}

.controls {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  justify-content: flex-end;
  gap: 8px;
}

.supplier {
  color: var(--text);
  font-weight: 500;
}

.permission {
  display: flex;
  align-items: flex-start;
  gap: 14px;
  padding: 18px 20px;
  border: 1px solid rgba(168, 115, 31, 0.28);
  border-radius: 12px;
  background: linear-gradient(135deg, rgba(168, 115, 31, 0.1), rgba(168, 115, 31, 0.03));
}

.permission-mark {
  width: 30px;
  height: 30px;
  flex: 0 0 30px;
  display: grid;
  place-items: center;
  border: 1px solid rgba(168, 115, 31, 0.35);
  border-radius: 50%;
  color: var(--warning);
  font-family: var(--font-display);
  font-size: 16px;
  font-weight: 600;
}

.permission h4 {
  margin: 0;
  font-size: 16px;
}

.permission p {
  margin: 6px 0 0;
  color: var(--muted);
  font-size: 12.5px;
  line-height: 1.75;
}

.code {
  color: var(--muted);
  font-size: 10.5px;
  letter-spacing: 0.04em;
}

.danger-text {
  color: var(--danger);
}

.rate {
  display: flex;
  flex-direction: column;
  gap: 5px;
  font-size: 12.5px;
}

.rate i,
.risk-score i {
  display: block;
  height: 4px;
  border-radius: 999px;
  background: rgba(29, 34, 26, 0.09);
  overflow: hidden;
}

.rate i b {
  display: block;
  height: 100%;
  border-radius: 999px;
  background: var(--success);
}

.risk-cell {
  display: flex;
  align-items: center;
  gap: 8px;
}

.risk-score {
  display: flex;
  flex-direction: column;
  gap: 4px;
  width: 52px;
  font-family: var(--font-mono);
  font-size: 11px;
}

.risk-score i b {
  display: block;
  height: 100%;
  border-radius: 999px;
  background: var(--accent);
}

.report-panel {
  animation: rise-in 320ms cubic-bezier(0.22, 1, 0.36, 1) both;
}

.head-actions {
  display: flex;
  align-items: center;
  gap: 8px;
}

.finding {
  padding: 16px 18px;
  border-left: 3px solid var(--accent);
  border-radius: 0 10px 10px 0;
  background: linear-gradient(90deg, rgba(177, 90, 42, 0.1), rgba(177, 90, 42, 0.02));
  color: var(--text-soft);
  font-size: 13.5px;
  line-height: 1.8;
}

.block {
  display: flex;
  flex-direction: column;
  gap: 2px;
}

.block-head {
  display: flex;
  justify-content: space-between;
  align-items: baseline;
  margin-bottom: 6px;
}

.block-head h4 {
  margin: 0;
  font-size: 15px;
}

.block-head span {
  color: var(--muted);
  font-family: var(--font-mono);
  font-size: 9.5px;
  letter-spacing: 0.08em;
}

.evidence,
.hypo {
  display: flex;
  align-items: center;
  gap: 10px;
  padding: 9px 0;
  border-bottom: 1px dashed var(--line);
  font-size: 12.5px;
}

.evidence:last-child,
.hypo:last-child {
  border-bottom: none;
}

.ref {
  color: var(--text-soft);
  font-size: 11.5px;
}

.note {
  color: var(--muted);
}

.hypo-text {
  flex: 1;
  color: var(--text-soft);
}

@media (max-width: 1000px) {
  .controls {
    justify-content: flex-start;
  }

  .panel-head {
    flex-direction: column;
  }
}

@media (max-width: 900px) {
  .supplier-risk {
    padding: 20px 18px 40px;
  }
}
</style>
