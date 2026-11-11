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
