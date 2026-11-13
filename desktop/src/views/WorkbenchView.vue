<template>
  <div class="biz-page">
    <section class="panel">
      <div class="panel-head">
        <div>
          <p class="kicker">Workbench</p>
          <h3 class="panel-title">业务概览</h3>
          <p class="panel-sub">采购、收货、库存与应付的当期状态；数据范围随登录权限收窄。</p>
        </div>
        <el-button size="small" :loading="loading" @click="load">刷新</el-button>
      </div>

      <div class="biz-kpi-row">
        <div class="metric">
          <span class="metric-label">待审批采购单</span>
          <strong class="metric-value">{{ kpi.pendingPoCount }}</strong>
          <span class="metric-note">DRAFT 状态</span>
        </div>
        <div class="metric">
          <span class="metric-label">未收齐订单</span>
          <strong class="metric-value">{{ kpi.openPoCount }}</strong>
          <span class="metric-note">APPROVED 且存在未收行</span>
        </div>
        <div class="metric">
          <span class="metric-label">库存总额</span>
          <strong class="metric-value" :title="money(kpi.stockAmount)">
            {{ moneyCompact(kpi.stockAmount) }}
          </strong>
          <span class="metric-note">在库批次成本</span>
        </div>
        <div class="metric">
          <span class="metric-label">草稿收货单</span>
          <strong class="metric-value">{{ kpi.draftGrnCount }}</strong>
          <span class="metric-note">待过账</span>
        </div>
        <div class="metric">
          <span class="metric-label">待放行发票</span>
          <strong class="metric-value">{{ kpi.pendingInvoiceCount }}</strong>
          <span class="metric-note">价差或存在阻断</span>
        </div>
        <div class="metric danger">
          <span class="metric-label">异常发票</span>
          <strong class="metric-value">{{ kpi.exceptionInvoiceCount }}</strong>
          <span class="metric-note">需填写理由放行</span>
        </div>
      </div>

      <p v-if="error" class="error-text">{{ error }}</p>
    </section>

    <section class="panel">
      <div class="panel-head">
        <div>
          <h3 class="panel-title">逾期未收齐订单</h3>
          <p class="panel-sub">交期已过但仍存在未收数量，按逾期天数排序。</p>
        </div>
      </div>
      <el-table :data="overdueOrders" size="small" border
                @row-click="(row) => openOrder(row.id)">
        <el-table-column prop="poNo" label="采购单号" width="190" />
        <el-table-column prop="supplierName" label="供应商" min-width="140" />
        <el-table-column prop="expectedDate" label="交期" width="110" />
        <el-table-column label="未收数量" width="110" align="right">
          <template #default="{ row }">{{ num(row.openQty) }}</template>
        </el-table-column>
        <el-table-column label="逾期天数" width="100" align="right">
          <template #default="{ row }">{{ row.overdueDays }}</template>
        </el-table-column>
      </el-table>
      <div v-if="!loading && !overdueOrders.length" class="empty-state">没有逾期订单</div>
    </section>

    <section class="panel">
      <div class="panel-head">
        <div>
          <h3 class="panel-title">异常与价差发票</h3>
          <p class="panel-sub">点击行进入应付发票并打开详情。</p>
        </div>
      </div>
      <el-table :data="riskyInvoices" size="small" border
                @row-click="(row) => openInvoice(row.id)">
        <el-table-column prop="invoiceNo" label="发票号" width="220" />
        <el-table-column prop="supplierName" label="供应商" min-width="140" />
        <el-table-column label="状态" width="110">
          <template #default="{ row }">
            <el-tag :type="row.status === 'EXCEPTION' ? 'danger' : 'warning'" size="small">
              {{ row.status === 'EXCEPTION' ? '存在阻断' : '有价差' }}
            </el-tag>
          </template>
        </el-table-column>
        <el-table-column label="价税合计" width="130" align="right">
          <template #default="{ row }">{{ money(row.amountTotal) }}</template>
        </el-table-column>
      </el-table>
      <div v-if="!loading && !riskyInvoices.length" class="empty-state">没有异常发票</div>
    </section>

    <section class="panel">
      <div class="panel-head">
        <div>
          <h3 class="panel-title">快捷入口</h3>
          <p class="panel-sub">新建单据，或把重交互的 Agent 场景放在全屏弹层里处理。</p>
        </div>
      </div>
      <div class="chip-row">
        <button type="button" class="chip" @click="newOrder">新建采购单</button>
        <button type="button" class="chip" @click="emit('open-overlay', 'entry')">单据录入</button>
        <button type="button" class="chip" @click="emit('open-overlay', 'supplier-risk')">
          供应商风险
        </button>
      </div>
    </section>
  </div>
</template>

<script setup>
import { onMounted, reactive, ref } from 'vue';
import { getWorkbench } from '../api';
import { newOrder as startNewOrder, openInvoice, openOrder } from '../workbenchState';

const props = defineProps({ session: { type: Object, required: true } });
const emit = defineEmits(['open-overlay']);

const loading = ref(false);
const error = ref('');
const kpi = reactive({
  pendingPoCount: 0,
  openPoCount: 0,
  draftGrnCount: 0,
  stockAmount: 0,
  pendingInvoiceCount: 0,
  exceptionInvoiceCount: 0
});
const overdueOrders = ref([]);
const riskyInvoices = ref([]);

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

function num(value) {
  return Number(value || 0).toLocaleString('zh-CN', { maximumFractionDigits: 4 });
}

function newOrder() {
  startNewOrder();
}

async function load() {
  loading.value = true;
  error.value = '';
  try {
    const data = await getWorkbench(props.session.token);
    Object.assign(kpi, data.kpi || {});
    overdueOrders.value = data.overdueOrders || [];
    riskyInvoices.value = data.riskyInvoices || [];
  } catch (e) {
    error.value = e.message;
  } finally {
    loading.value = false;
  }
}

onMounted(load);
</script>
