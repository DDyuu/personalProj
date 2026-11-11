let backendUrl = 'http://127.0.0.1:8080';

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

export async function trackIntent(token, intent, targetRef) {
  return requestJson('/api/agent/track', {
    method: 'POST', token, body: { intent, targetRef }
  });
}
