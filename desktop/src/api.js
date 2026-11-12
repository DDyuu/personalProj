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
