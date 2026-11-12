<template>
  <div class="supplier-risk">
    <section class="panel">
      <div class="head">
        <div>
          <h3>供应商风险复核</h3>
          <p class="hint">
            基于交期、收货价差、发票差异的横向复核；复核报告只给出建议，不会自动下单或付款。
          </p>
        </div>
        <div class="controls">
          <el-select v-model="days" style="width: 130px" @change="loadSuppliers">
            <el-option label="近 90 天" :value="90" />
            <el-option label="近 180 天" :value="180" />
            <el-option label="近 365 天" :value="365" />
          </el-select>
          <el-checkbox v-model="forceReview">强制重跑</el-checkbox>
          <el-button :loading="batchReviewing" @click="batchReview">
            批量复核高风险
          </el-button>
          <el-button :loading="loading" @click="loadAll">刷新</el-button>
        </div>
      </div>

      <el-alert v-if="error" type="error" :title="error" :closable="false" />

      <el-table :data="suppliers" size="small" border v-loading="loading">
        <el-table-column label="供应商" min-width="180">
          <template #default="{ row }">
            <div class="supplier">{{ row.supplierName }}</div>
            <div class="code">{{ row.supplierCode }}</div>
          </template>
        </el-table-column>
        <el-table-column label="及时率" width="110">
          <template #default="{ row }">
            {{ row.onTimeRate == null ? '—' : `${(row.onTimeRate * 100).toFixed(1)}%` }}
          </template>
        </el-table-column>
        <el-table-column label="逾期" width="120">
          <template #default="{ row }">
            {{ row.lateCount }} 张 / 最长 {{ row.maxOverdueDays }} 天
          </template>
        </el-table-column>
        <el-table-column label="价格偏差" width="130">
          <template #default="{ row }">
            {{ row.priceVarCount }} 笔 / 最高 {{ Number(row.maxPriceDev || 0).toFixed(1) }}%
          </template>
        </el-table-column>
        <el-table-column label="发票差异" width="110">
          <template #default="{ row }">
            {{ row.invoiceVarCount }} 张
            <span v-if="row.invoiceExceptionCount">（异常 {{ row.invoiceExceptionCount }}）</span>
          </template>
        </el-table-column>
        <el-table-column label="采购金额" width="130">
          <template #default="{ row }">{{ money(row.totalAmount) }}</template>
        </el-table-column>
        <el-table-column label="风险" width="90">
          <template #default="{ row }">
            <el-tag :type="tagType(row.riskLevel)" size="small">{{ row.riskLevel }}</el-tag>
          </template>
        </el-table-column>
        <el-table-column label="操作" width="110" fixed="right">
          <template #default="{ row }">
            <el-button size="small" type="primary"
                       :loading="reviewing === row.supplierCode"
                       @click="review(row)">复核</el-button>
          </template>
        </el-table-column>
      </el-table>
      <p v-if="!loading && !suppliers.length" class="empty">没有可复核的供应商</p>
    </section>

    <section v-if="currentReport" class="panel">
      <div class="head">
        <h3>复核报告</h3>
        <div class="head-actions">
          <el-button size="small" :loading="reviewing === currentReport.aggregateId"
                     @click="review({ supplierCode: currentReport.aggregateId }, true)">
            强制重跑
          </el-button>
          <el-tag :type="tagType(currentReport.severity)" size="large">
            {{ currentReport.severity }}
          </el-tag>
        </div>
      </div>
      <el-descriptions :column="3" border size="small">
        <el-descriptions-item label="供应商">{{ currentReport.aggregateId }}</el-descriptions-item>
        <el-descriptions-item label="规则">{{ currentReport.ruleCode }}</el-descriptions-item>
        <el-descriptions-item label="生成时间">{{ currentReport.createdAt }}</el-descriptions-item>
      </el-descriptions>

      <p class="finding">{{ currentReport.finding }}</p>

      <div class="block">
        <h4>证据</h4>
        <div v-for="(item, index) in currentReport.evidence || []" :key="index" class="evidence">
          <el-tag size="small" effect="plain">{{ item.type }}</el-tag>
          <span class="ref">{{ item.ref }}</span>
          <span class="note">{{ item.note }}</span>
        </div>
      </div>

      <div class="block">
        <h4>原因假设</h4>
        <div v-for="(item, index) in currentReport.hypotheses || []" :key="index" class="hypo">
          <span>{{ item.cause }}</span>
          <el-progress :percentage="Math.round((item.confidence || 0) * 100)"
                       :stroke-width="6" style="width: 180px" />
        </div>
      </div>

      <el-alert v-if="currentReport.suggestedAction" type="warning" :closable="false"
                :title="`建议动作：${currentReport.suggestedAction}`" />
    </section>

    <section class="panel">
      <div class="head">
        <h3>历史复核报告</h3>
        <el-button size="small" :loading="loadingReports" @click="loadReports">刷新</el-button>
      </div>
      <el-table :data="reports" size="small" border @row-click="showReport">
        <el-table-column prop="id" label="ID" width="70" />
        <el-table-column prop="aggregateId" label="供应商" width="130" />
        <el-table-column label="等级" width="90">
          <template #default="{ row }">
            <el-tag :type="tagType(row.severity)" size="small">{{ row.severity }}</el-tag>
          </template>
        </el-table-column>
        <el-table-column prop="finding" label="结论" min-width="320" show-overflow-tooltip />
        <el-table-column prop="createdAt" label="时间" width="190" />
      </el-table>
      <p v-if="!loadingReports && !reports.length" class="empty">还没有复核报告</p>
    </section>
  </div>
</template>

<script setup>
import { onMounted, ref } from 'vue';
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
const error = ref('');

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
  } catch (e) {
    error.value = e.message;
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

function tagType(level) {
  if (level === 'critical') return 'danger';
  if (level === 'warn') return 'warning';
  return 'success';
}

function money(value) {
  if (value == null) return '—';
  return `¥${Number(value).toLocaleString('zh-CN', { maximumFractionDigits: 2 })}`;
}
</script>

<style scoped>
.supplier-risk { height: 100%; overflow: auto; padding: 20px; display: flex;
                 flex-direction: column; gap: 16px; }
.panel { border: 1px solid #eee; border-radius: 8px; padding: 16px;
         display: flex; flex-direction: column; gap: 12px; }
.head { display: flex; justify-content: space-between; align-items: flex-start; gap: 16px; }
.head-actions { display: flex; align-items: center; gap: 8px; }
.head h3 { margin: 0; font-size: 15px; }
.hint { margin: 6px 0 0; color: #777; font-size: 12px; }
.controls { display: flex; gap: 8px; }
.supplier { font-weight: 500; }
.code { color: #888; font-size: 12px; }
.finding { margin: 0; padding: 12px; background: #f7f7f8; border-radius: 8px;
           font-size: 14px; line-height: 1.7; }
.block h4 { margin: 0 0 8px; font-size: 14px; }
.evidence, .hypo { display: flex; align-items: center; gap: 8px;
                   padding: 6px 0; border-bottom: 1px dashed #eee; font-size: 13px; }
.evidence:last-child, .hypo:last-child { border-bottom: none; }
.ref { font-family: monospace; color: #333; }
.note { color: #666; }
.empty { color: #888; font-size: 13px; margin: 0; }
</style>
