/** 前端权限判定：只用于按钮显隐与文案，真正的权限校验在 BFF。 */

export function hasPermission(session, code) {
  return Array.isArray(session?.permissions) && session.permissions.includes(code);
}

export function hasRole(session, role) {
  return Array.isArray(session?.roles) && session.roles.includes(role);
}
