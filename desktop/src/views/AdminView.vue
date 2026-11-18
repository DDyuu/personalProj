<template>
  <div class="admin biz-page">
    <section class="panel">
      <div class="panel-head">
        <div>
          <p class="kicker">Admin console</p>
          <h3 class="panel-title">管理中心</h3>
          <p class="panel-sub">审批敏感操作，查看工具调用与各用户的读写记录。</p>
        </div>
        <div class="head-actions">
          <el-tag v-if="pendingCount" type="warning" size="small">
            待审批 {{ pendingCount }}
          </el-tag>
          <el-button size="small" :loading="loading" @click="refresh">刷新</el-button>
        </div>
      </div>

      <el-tabs v-model="tab" @tab-change="onTabChange">
        <el-tab-pane label="待审批" name="approvals">
          <div class="filters">
            <el-select v-model="approvalFilter.status" size="small" style="width: 140px"
                       placeholder="全部状态" @change="loadApprovals">
              <el-option label="全部状态" value="" />
              <el-option label="待审批" value="pending" />
              <el-option label="已通过" value="approved" />
              <el-option label="已执行" value="executed" />
              <el-option label="已驳回" value="rejected" />
              <el-option label="执行失败" value="failed" />
              <el-option label="已过期" value="expired" />
            </el-select>
            <el-select v-model="approvalFilter.userId" size="small" style="width: 160px"
                       placeholder="全部申请人" clearable @change="loadApprovals">
              <el-option v-for="user in users" :key="user.user_id"
                         :label="userLabel(user.user_id)" :value="user.user_id" />
            </el-select>
          </div>

          <el-table v-loading="loading" :data="approvals" size="small" border
                    empty-text="没有待审批记录">
            <el-table-column type="expand">
              <template #default="{ row }">
                <pre class="payload">{{ pretty(row.payload) }}</pre>
                <p v-if="row.execution_result" class="payload-note">
                  执行结果：{{ pretty(row.execution_result) }}
                </p>
                <p v-if="row.error" class="payload-error">失败原因：{{ row.error }}</p>
                <p v-if="row.decision_note" class="payload-note">
                  审批意见：{{ row.decision_note }}
                </p>
              </template>
            </el-table-column>
            <el-table-column prop="id" label="#" width="64" />
            <el-table-column label="申请人" width="110">
              <template #default="{ row }">{{ userLabel(row.requested_by) }}</template>
            </el-table-column>
            <el-table-column prop="permission_code" label="权限" width="170" />
            <el-table-column prop="action_type" label="动作" width="140" />
            <el-table-column label="目标" min-width="150">
              <template #default="{ row }">
                <span class="mono">{{ row.target_type }} · {{ row.target_id }}</span>
              </template>
            </el-table-column>
            <el-table-column label="状态" width="100">
              <template #default="{ row }">
                <el-tag :type="approvalTagType(row.status)" size="small">
                  {{ approvalLabel(row.status) }}
                </el-tag>
              </template>
            </el-table-column>
            <el-table-column label="创建时间" width="160">
              <template #default="{ row }">{{ formatTime(row.created_at) }}</template>
            </el-table-column>
            <el-table-column label="操作" width="150" fixed="right">
              <template #default="{ row }">
                <template v-if="row.status === 'pending'">
                  <el-button link type="primary" size="small"
                             @click="approve(row)">通过</el-button>
                  <el-button link type="danger" size="small"
                             @click="reject(row)">驳回</el-button>
                </template>
                <span v-else class="muted">—</span>
              </template>
            </el-table-column>
          </el-table>
        </el-tab-pane>

        <el-tab-pane label="工具调用" name="tools">
          <div class="filters">
            <el-select v-model="toolFilter.userId" size="small" style="width: 160px"
                       placeholder="全部用户" clearable @change="loadTools">
              <el-option v-for="user in users" :key="user.user_id"
                         :label="userLabel(user.user_id)" :value="user.user_id" />
            </el-select>
            <el-select v-model="toolFilter.riskLevel" size="small" style="width: 130px"
                       placeholder="全部风险" @change="loadTools">
              <el-option label="全部风险" value="" />
              <el-option label="READ" value="READ" />
              <el-option label="DRAFT" value="DRAFT" />
              <el-option label="WRITE" value="WRITE" />
            </el-select>
            <el-input v-model="toolFilter.toolName" size="small" style="width: 200px"
                      placeholder="工具名" clearable @keyup.enter="loadTools" />
            <el-select v-model="toolFilter.ok" size="small" style="width: 120px"
                       placeholder="全部结果" @change="loadTools">
              <el-option label="全部结果" value="" />
              <el-option label="成功" value="true" />
              <el-option label="失败" value="false" />
            </el-select>
          </div>

          <el-table v-loading="loading" :data="toolCalls" size="small" border
                    empty-text="没有工具调用记录">
            <el-table-column type="expand">
              <template #default="{ row }">
                <pre class="payload">{{ pretty(row.args) }}</pre>
              </template>
            </el-table-column>
            <el-table-column label="时间" width="160">
              <template #default="{ row }">{{ formatTime(row.created_at) }}</template>
            </el-table-column>
            <el-table-column label="用户" width="110">
              <template #default="{ row }">{{ userLabel(row.user_id) }}</template>
            </el-table-column>
            <el-table-column prop="mode" label="模式" width="90" />
            <el-table-column prop="tool_name" label="工具" width="180" />
            <el-table-column prop="risk_level" label="风险" width="90">
              <template #default="{ row }">
                <el-tag :type="riskTagType(row.risk_level)" size="small">
                  {{ row.risk_level }}
                </el-tag>
              </template>
            </el-table-column>
            <el-table-column label="结果" width="80">
              <template #default="{ row }">
                <el-tag :type="row.ok ? 'success' : 'danger'" size="small">
                  {{ row.ok ? 'ok' : 'fail' }}
                </el-tag>
              </template>
            </el-table-column>
            <el-table-column prop="duration_ms" label="耗时(ms)" width="100" />
            <el-table-column prop="run_id" label="Run" min-width="220" show-overflow-tooltip />
          </el-table>
        </el-tab-pane>

        <el-tab-pane label="读写记录" name="operations">
          <div class="filters">
            <el-select v-model="operationFilter.userId" size="small" style="width: 160px"
                       placeholder="全部用户" clearable @change="loadOperations">
              <el-option v-for="user in users" :key="user.user_id"
                         :label="userLabel(user.user_id)" :value="user.user_id" />
            </el-select>
            <el-input v-model="operationFilter.permissionCode" size="small" style="width: 200px"
                      placeholder="权限码，如 po.approve" clearable @keyup.enter="loadOperations" />
            <el-select v-model="operationFilter.resultStatus" size="small" style="width: 130px"
                       placeholder="全部结果" @change="loadOperations">
              <el-option label="全部结果" value="" />
              <el-option label="成功" value="ok" />
              <el-option label="失败" value="fail" />
              <el-option label="无权限" value="forbidden" />
            </el-select>
          </div>

          <el-table v-loading="loading" :data="operations" size="small" border
                    empty-text="没有操作记录">
            <el-table-column type="expand">
              <template #default="{ row }">
                <pre class="payload">{{ pretty(row.params) }}</pre>
              </template>
            </el-table-column>
            <el-table-column label="时间" width="160">
              <template #default="{ row }">{{ formatTime(row.created_at) }}</template>
            </el-table-column>
            <el-table-column label="用户" width="110">
              <template #default="{ row }">{{ userLabel(row.user_id) }}</template>
            </el-table-column>
            <el-table-column prop="source" label="来源" width="80" />
            <el-table-column prop="permission_code" label="权限" width="170" />
            <el-table-column prop="operation" label="操作" min-width="200" />
            <el-table-column label="结果" width="100">
              <template #default="{ row }">
                <el-tag :type="row.result_status === 'ok' ? 'success' : 'danger'" size="small">
                  {{ row.result_status }}
                </el-tag>
              </template>
            </el-table-column>
            <el-table-column prop="approval_id" label="审批号" width="90" />
          </el-table>
        </el-tab-pane>
      </el-tabs>
    </section>
  </div>
</template>

<script setup>
import { onMounted, reactive, ref } from 'vue';
import { ElMessage, ElMessageBox } from 'element-plus';
import {
  adminApprovalPendingCount, adminDecideApproval, adminListApprovals,
  adminListOperations, adminListToolCalls, adminListUsers
} from '../api';

const props = defineProps({ session: { type: Object, required: true } });

const tab = ref('approvals');
const loading = ref(false);
const pendingCount = ref(0);
const users = ref([]);
const approvals = ref([]);
const toolCalls = ref([]);
const operations = ref([]);

const approvalFilter = reactive({ status: 'pending', userId: '' });
const toolFilter = reactive({ userId: '', riskLevel: '', toolName: '', ok: '' });
const operationFilter = reactive({ userId: '', permissionCode: '', resultStatus: '' });

onMounted(async () => {
  await Promise.all([loadUsers(), loadPendingCount(), loadApprovals()]);
});

function onTabChange(name) {
  if (name === 'tools' && !toolCalls.value.length) loadTools();
  if (name === 'operations' && !operations.value.length) loadOperations();
}

function refresh() {
  loadPendingCount();
  if (tab.value === 'approvals') loadApprovals();
  if (tab.value === 'tools') loadTools();
  if (tab.value === 'operations') loadOperations();
}

async function loadUsers() {
  try {
    users.value = await adminListUsers(props.session.token);
  } catch (e) {
    ElMessage.error(e.message);
  }
}

async function loadPendingCount() {
  try {
    const data = await adminApprovalPendingCount(props.session.token);
    pendingCount.value = Number(data?.count || 0);
  } catch {
    // 徽标失败不影响主流程
  }
}

async function loadApprovals() {
  loading.value = true;
  try {
    approvals.value = await adminListApprovals(props.session.token, {
      status: approvalFilter.status,
      userId: approvalFilter.userId,
      limit: 100
    });
  } catch (e) {
    ElMessage.error(e.message);
  } finally {
    loading.value = false;
  }
}

async function loadTools() {
  loading.value = true;
  try {
    toolCalls.value = await adminListToolCalls(props.session.token, {
      userId: toolFilter.userId,
      riskLevel: toolFilter.riskLevel,
      toolName: toolFilter.toolName,
      ok: toolFilter.ok,
      limit: 200
    });
  } catch (e) {
    ElMessage.error(e.message);
  } finally {
    loading.value = false;
  }
}

async function loadOperations() {
  loading.value = true;
  try {
    operations.value = await adminListOperations(props.session.token, {
      userId: operationFilter.userId,
      permissionCode: operationFilter.permissionCode,
      resultStatus: operationFilter.resultStatus,
      limit: 200
    });
  } catch (e) {
    ElMessage.error(e.message);
  } finally {
    loading.value = false;
  }
}

async function approve(row) {
  let note = '';
  try {
    const { value } = await ElMessageBox.prompt(
      `确认通过审批 #${row.id}？通过后将立即执行 ${row.action_type}。`,
      '通过审批',
      { inputPlaceholder: '审批意见（可选）', inputValue: '' }
    );
    note = (value || '').trim();
  } catch {
    return;
  }
  loading.value = true;
  try {
    const result = await adminDecideApproval(props.session.token, row.id, true, note);
    if (result?.status === 'failed') {
      ElMessage.error(`审批已通过，但执行失败：${result.error || '未知错误'}`);
    } else {
      ElMessage.success(`审批 #${row.id} 已通过并执行`);
    }
    await Promise.all([loadApprovals(), loadPendingCount()]);
  } catch (e) {
    ElMessage.error(e.message);
  } finally {
    loading.value = false;
  }
}

async function reject(row) {
  let note = '';
  try {
    const { value } = await ElMessageBox.prompt(
      `驳回审批 #${row.id}，请填写理由。`,
      '驳回审批',
      {
        inputPlaceholder: '必填，例如：数量与合同不一致',
        inputValidator: (v) => (v && v.trim() ? true : '请填写驳回理由')
      }
    );
    note = (value || '').trim();
  } catch {
    return;
  }
  loading.value = true;
  try {
    await adminDecideApproval(props.session.token, row.id, false, note);
    ElMessage.success(`审批 #${row.id} 已驳回`);
    await Promise.all([loadApprovals(), loadPendingCount()]);
  } catch (e) {
    ElMessage.error(e.message);
  } finally {
    loading.value = false;
  }
}

function userLabel(userId) {
  const user = users.value.find((item) => Number(item.user_id) === Number(userId));
  if (!user) return userId == null ? '—' : `#${userId}`;
  return user.nick_name || user.user_name || `#${userId}`;
}

function approvalLabel(status) {
  const labels = {
    pending: '待审批',
    approved: '已通过',
    executing: '执行中',
    executed: '已执行',
    rejected: '已驳回',
    failed: '执行失败',
    expired: '已过期'
  };
  return labels[status] || status;
}

function approvalTagType(status) {
  if (status === 'executed') return 'success';
  if (status === 'pending') return 'warning';
  if (status === 'rejected' || status === 'failed') return 'danger';
  if (status === 'expired') return 'info';
  return '';
}

function riskTagType(risk) {
  if (risk === 'WRITE') return 'danger';
  if (risk === 'DRAFT') return 'warning';
  return 'info';
}

function formatTime(value) {
  if (!value) return '—';
  const date = new Date(value);
  return Number.isNaN(date.getTime()) ? String(value) : date.toLocaleString('zh-CN');
}

function pretty(value) {
  if (value == null) return '—';
  if (typeof value === 'string') {
    try {
      return JSON.stringify(JSON.parse(value), null, 2);
    } catch {
      return value;
    }
  }
  try {
    return JSON.stringify(value, null, 2);
  } catch {
    return String(value);
  }
}
</script>

<style scoped>
.admin {
  height: 100%;
  overflow: auto;
}

.filters {
  display: flex;
  flex-wrap: wrap;
  gap: 8px;
  margin-bottom: 10px;
}

.panel :deep(.el-tabs__content) {
  overflow: visible;
}

.mono {
  font-family: var(--font-mono);
  font-size: 11.5px;
  color: var(--text-soft);
}

.muted {
  color: var(--faint);
}

.payload {
  margin: 0 0 8px;
  padding: 10px 12px;
  max-height: 220px;
  overflow: auto;
  border-radius: 6px;
  background: rgba(15, 23, 42, 0.045);
  color: var(--text-soft);
  font-family: var(--font-mono);
  font-size: 11px;
  white-space: pre-wrap;
  word-break: break-all;
}

.payload-note {
  margin: 0 0 6px;
  color: var(--muted);
  font-size: 12px;
}

.payload-error {
  margin: 0 0 6px;
  color: var(--danger, #b91c1c);
  font-size: 12px;
}
</style>
