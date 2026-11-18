// Electron 主进程通过 preload 注入 erpBridge；纯浏览器（容器化 nginx）场景没有 erpBridge，
// 此时用相对路径 /api，由 nginx 反代到后端，天然同源无 CORS。
let backendUrl = window.erpBridge ? 'http://127.0.0.1:8080' : '';

export async function initBackend() {
  if (window.erpBridge?.getBackendUrl) {
    backendUrl = await window.erpBridge.getBackendUrl();
  }
}

export function getBackendUrl() {
  return backendUrl;
}

export async function login(username, password) {
  const response = await fetch(`${backendUrl}/api/auth/login`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ username, password })
  });
  if (!response.ok) {
    throw new Error(response.status === 401 ? '用户名或密码错误' : `登录失败(${response.status})`);
  }
  return response.json();
}

export async function ask(token, question) {
  const response = await fetch(`${backendUrl}/api/agent/chat`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json', Authorization: `Bearer ${token}` },
    body: JSON.stringify({ question })
  });
  if (!response.ok) {
    throw new Error(`请求失败(${response.status})`);
  }
  return response.json();
}

export async function assistantChat(token, question, history = []) {
  return requestJson('/api/agent/assistant', {
    method: 'POST',
    token,
    body: { question, history }
  });
}

/**
 * 采购助手 SSE 流。
 * handlers.onToken(text) / handlers.onTool({name,status}) 实时回调，
 * 返回值是 done 事件里的最终元数据（citations、tool_calls、status）。
 */
export async function assistantChatStream(token, question, history = [], handlers = {}) {
  const response = await fetch(`${backendUrl}/api/agent/assistant/stream`, {
    method: 'POST',
    headers: {
      'Content-Type': 'application/json',
      Accept: 'text/event-stream',
      ...(token ? { Authorization: `Bearer ${token}` } : {})
    },
    body: JSON.stringify({ question, history })
  });
  if (!response.ok) {
    let message = `请求失败(${response.status})`;
    try {
      const data = await response.json();
      message = data.message || data.detail || data.error || message;
    } catch {
      // 错误体不是 JSON 时保留状态码文案
    }
    const error = new Error(message);
    error.status = response.status;
    throw error;
  }
  if (!response.body) {
    throw new Error('当前环境不支持流式响应');
  }

  const reader = response.body.getReader();
  const decoder = new TextDecoder('utf-8');
  let buffer = '';
  let eventType = 'message';
  let dataLines = [];
  let done = null;

  function dispatch() {
    if (!dataLines.length) {
      eventType = 'message';
      return;
    }
    const raw = dataLines.join('\n');
    const currentType = eventType;
    eventType = 'message';
    dataLines = [];
    let data;
    try {
      data = JSON.parse(raw);
    } catch {
      return;
    }
    if (currentType === 'token') {
      handlers.onToken?.(data.text || '');
    } else if (currentType === 'tool') {
      handlers.onTool?.(data);
    } else if (currentType === 'done') {
      done = data;
    } else if (currentType === 'error') {
      throw new Error(data.message || '流式响应失败');
    }
  }

  function processLine(rawLine) {
    const line = rawLine.replace(/\r$/, '');
    if (line === '') {
      dispatch();
      return;
    }
    if (line.startsWith('event:')) {
      eventType = line.slice(6).trim();
    } else if (line.startsWith('data:')) {
      dataLines.push(line.slice(5).trim());
    }
  }

  try {
    while (true) {
      const { value, done: finished } = await reader.read();
      if (finished) break;
      buffer += decoder.decode(value, { stream: true });
      let index;
      while ((index = buffer.indexOf('\n')) >= 0) {
        const line = buffer.slice(0, index);
        buffer = buffer.slice(index + 1);
        processLine(line);
      }
    }
    buffer += decoder.decode();
    if (buffer) processLine(buffer);
    dispatch();
  } finally {
    reader.releaseLock();
  }
  return done;
}

async function requestJson(path, { method = 'GET', token, body } = {}) {
  const response = await fetch(`${backendUrl}${path}`, {
    method,
    headers: {
      'Content-Type': 'application/json',
      ...(token ? { Authorization: `Bearer ${token}` } : {})
    },
    body: body === undefined ? undefined : JSON.stringify(body)
  });
  if (!response.ok) {
    let message = `请求失败(${response.status})`;
    try {
      const data = await response.json();
      message = data.message || data.detail || data.error || message;
    } catch {
      // 错误体不是 JSON 时保留状态码文案
    }
    const error = new Error(message);
    error.status = response.status;
    throw error;
  }
  if (response.status === 204 || response.status === 205) {
    return null;
  }
  return response.json();
}

export async function extractDocument(token, { fileName, contentType, contentBase64 }) {
  return requestJson('/api/agent/entry/extract', {
    method: 'POST',
    token,
    body: { fileName, contentType, contentBase64 }
  });
}

export async function entryChat(token, body) {
  return requestJson('/api/agent/entry/chat', { method: 'POST', token, body });
}

/**
 * 单据录入 SSE：阶段事件 + 最终结果。
 * handlers.onStage({stage, message}) 实时回调，返回值为完整业务结果。
 */
export async function entryChatStream(token, body, handlers = {}) {
  const response = await fetch(`${backendUrl}/api/agent/entry/stream`, {
    method: 'POST',
    headers: {
      'Content-Type': 'application/json',
      Accept: 'text/event-stream',
      ...(token ? { Authorization: `Bearer ${token}` } : {})
    },
    body: JSON.stringify(body)
  });
  if (!response.ok) {
    let message = `请求失败(${response.status})`;
    try {
      const data = await response.json();
      message = data.message || data.detail || data.error || message;
    } catch {
      // 错误体不是 JSON 时保留状态码文案
    }
    throw new Error(message);
  }
  if (!response.body) {
    throw new Error('当前环境不支持流式响应');
  }

  const reader = response.body.getReader();
  const decoder = new TextDecoder('utf-8');
  let buffer = '';
  let eventType = 'message';
  let dataLines = [];
  let result = null;

  function dispatch() {
    if (!dataLines.length) {
      eventType = 'message';
      return;
    }
    const raw = dataLines.join('\n');
    const currentType = eventType;
    eventType = 'message';
    dataLines = [];
    let data;
    try {
      data = JSON.parse(raw);
    } catch {
      return;
    }
    if (currentType === 'stage') {
      handlers.onStage?.(data);
    } else if (currentType === 'result') {
      result = data;
    } else if (currentType === 'error') {
      throw new Error(data.message || '单据对话失败');
    }
  }

  function processLine(rawLine) {
    const line = rawLine.replace(/\r$/, '');
    if (line === '') {
      dispatch();
      return;
    }
    if (line.startsWith('event:')) {
      eventType = line.slice(6).trim();
    } else if (line.startsWith('data:')) {
      dataLines.push(line.slice(5).trim());
    }
  }

  try {
    while (true) {
      const { value, done: finished } = await reader.read();
      if (finished) break;
      buffer += decoder.decode(value, { stream: true });
      let index;
      while ((index = buffer.indexOf('\n')) >= 0) {
        processLine(buffer.slice(0, index));
        buffer = buffer.slice(index + 1);
      }
    }
    buffer += decoder.decode();
    if (buffer) processLine(buffer);
    dispatch();
  } finally {
    reader.releaseLock();
  }
  if (!result) {
    throw new Error('流式响应缺少结果');
  }
  return result;
}

export async function listSupplierRisk(token, days = 180) {
  return requestJson(`/api/agent/supplier-risk/suppliers?days=${days}`, { token });
}

export async function reviewSupplierRisk(token, supplierCode, periodDays = 180,
                                          force = false) {
  return requestJson('/api/agent/supplier-risk/review', {
    method: 'POST',
    token,
    body: { supplierCode, periodDays, force }
  });
}

export async function reviewHighRiskSuppliers(token, periodDays = 180,
                                              minLevel = 'critical', limit = 5,
                                              force = false) {
  return requestJson('/api/agent/supplier-risk/review-high-risk', {
    method: 'POST',
    token,
    body: { periodDays, limit, minLevel, force }
  });
}

export async function listSupplierRiskReports(token, limit = 20) {
  return requestJson(`/api/agent/supplier-risk/reports?limit=${limit}`, { token });
}

export async function listEntryActions(token, status = 'pending') {
  return requestJson(
    `/api/agent/entry/actions?status=${encodeURIComponent(status)}&limit=50`,
    { token }
  );
}

export async function getEntryAction(token, id) {
  return requestJson(`/api/agent/entry/actions/${id}`, { token });
}

export async function approveEntryAction(token, id, body) {
  return requestJson(`/api/agent/entry/actions/${id}/approve`, {
    method: 'POST', token, body
  });
}

export async function rejectEntryAction(token, id, reason) {
  return requestJson(`/api/agent/entry/actions/${id}/reject`, {
    method: 'POST', token, body: { reason }
  });
}

export async function postGrn(token, grnId) {
  return requestJson(`/api/grn/${grnId}/post`, { method: 'POST', token });
}

export async function listApInvoices(token, status) {
  const statusQuery = status ? `&status=${encodeURIComponent(status)}` : '';
  return requestJson(`/api/ap/invoices?limit=50${statusQuery}`, { token });
}

export async function getApInvoice(token, id) {
  return requestJson(`/api/ap/invoices/${id}`, { token });
}

export async function registerApInvoice(token, payload) {
  return requestJson('/api/ap/invoices', { method: 'POST', token, body: payload });
}

export async function approveApInvoice(token, id, reason) {
  return requestJson(`/api/ap/invoices/${id}/approve`, {
    method: 'POST', token, body: { reason }
  });
}

export async function listApAccruals(token, period, status) {
  const params = new URLSearchParams();
  if (period) params.set('period', period);
  if (status) params.set('status', status);
  const query = params.toString();
  return requestJson(`/api/ap/accruals${query ? `?${query}` : ''}`, { token });
}

export async function generateApAccruals(token, period) {
  return requestJson('/api/ap/accruals/generate', {
    method: 'POST', token, body: { period }
  });
}

export async function trackIntent(token, intent, targetRef) {
  return requestJson('/api/agent/track', {
    method: 'POST', token, body: { intent, targetRef }
  });
}

function queryString(params = {}) {
  const search = new URLSearchParams();
  Object.entries(params).forEach(([key, value]) => {
    if (value !== undefined && value !== null && value !== '') {
      search.set(key, value);
    }
  });
  const text = search.toString();
  return text ? `?${text}` : '';
}

export async function getWorkbench(token) {
  return requestJson('/api/biz/workbench', { token });
}

export async function postPoApprove(token, id) {
  return requestJson(`/api/po/${id}/approve`, { method: 'POST', token });
}

export async function listPurchaseOrders(token, params = {}) {
  return requestJson(`/api/biz/purchase-orders${queryString(params)}`, { token });
}

export async function getPurchaseOrder(token, id) {
  return requestJson(`/api/biz/purchase-orders/${id}`, { token });
}

export async function createPurchaseOrder(token, payload) {
  return requestJson('/api/biz/purchase-orders', { method: 'POST', token, body: payload });
}

export async function createReceiptFromPo(token, poId, payload) {
  return requestJson(`/api/biz/purchase-orders/${poId}/receipts`, {
    method: 'POST', token, body: payload
  });
}

export async function listReceipts(token, params = {}) {
  return requestJson(`/api/biz/receipts${queryString(params)}`, { token });
}

export async function getReceipt(token, id) {
  return requestJson(`/api/biz/receipts/${id}`, { token });
}

export async function listStockBatches(token, params = {}) {
  return requestJson(`/api/biz/stock/batches${queryString(params)}`, { token });
}

export async function listStockMovements(token, params = {}) {
  return requestJson(`/api/biz/stock/movements${queryString(params)}`, { token });
}

export async function getStockSummary(token) {
  return requestJson('/api/biz/stock/summary', { token });
}

export async function listMasterSuppliers(token) {
  return requestJson('/api/biz/master/suppliers', { token });
}

export async function listMasterWarehouses(token) {
  return requestJson('/api/biz/master/warehouses', { token });
}

export async function listMasterMaterials(token, keyword) {
  return requestJson(`/api/biz/master/materials${queryString({ keyword })}`, { token });
}

// ---------- 敏感操作审批 ----------

export async function requestApproval(token, payload) {
  return requestJson('/api/approvals', { method: 'POST', token, body: payload });
}

export async function listMyApprovals(token, status = '') {
  return requestJson(`/api/approvals/mine${queryString({ status })}`, { token });
}

export async function adminListApprovals(token, params = {}) {
  return requestJson(`/api/admin/approvals${queryString(params)}`, { token });
}

export async function adminApprovalPendingCount(token) {
  return requestJson('/api/admin/approvals/pending-count', { token });
}

export async function adminDecideApproval(token, id, approve, note = '') {
  const action = approve ? 'approve' : 'reject';
  return requestJson(`/api/admin/approvals/${id}/${action}`, {
    method: 'POST', token, body: { note }
  });
}

// ---------- 审计 ----------

export async function adminListToolCalls(token, params = {}) {
  return requestJson(`/api/admin/audit/tool-calls${queryString(params)}`, { token });
}

export async function adminListOperations(token, params = {}) {
  return requestJson(`/api/admin/audit/operations${queryString(params)}`, { token });
}

export async function adminListUsers(token) {
  return requestJson('/api/admin/audit/users', { token });
}
