import { ref } from 'vue';
import { ElMessage } from 'element-plus';
import { listMyApprovals, requestApproval } from './api';

/**
 * 提交敏感动作审批。后端负责权限与目标校验，前端只负责发起。
 * 返回审批单；失败时提示并返回 null。
 */
export async function submitApproval(token, body) {
  try {
    const result = await requestApproval(token, body);
    ElMessage.success(`已提交审批 #${result.id}，等待管理员处理`);
    return result;
  } catch (e) {
    ElMessage.error(e.message || '提交审批失败');
    return null;
  }
}

/**
 * 当前用户待审批列表：用于列表/详情回显「审批中」并阻止重复提交。
 * 只有拥有 approval.request 的角色才会发起查询。
 */
export function usePendingApprovals(session) {
  const pendingApprovals = ref([]);

  async function refreshPendingApprovals() {
    if (!Array.isArray(session?.permissions)
        || !session.permissions.includes('approval.request')) {
      pendingApprovals.value = [];
      return;
    }
    try {
      pendingApprovals.value = await listMyApprovals(session.token, 'pending');
    } catch {
      pendingApprovals.value = [];
    }
  }

  function pendingFor(targetType, targetId) {
    if (targetId === undefined || targetId === null) return null;
    return pendingApprovals.value.find((item) => item.target_type === targetType
      && String(item.target_id) === String(targetId)) || null;
  }

  function pendingIdsOf(targetType) {
    return pendingApprovals.value
      .filter((item) => item.target_type === targetType)
      .map((item) => Number(item.target_id));
  }

  return { pendingApprovals, refreshPendingApprovals, pendingFor, pendingIdsOf };
}
