import { nextTick, reactive } from 'vue';

/** 业务主体页签与焦点：由工作台/详情按钮驱动，App.vue 只读。 */
export const bizNav = reactive({
  tab: 'workbench',
  orderFocusId: null,
  orderFocusTick: 0,
  orderCreateTick: 0,
  invoiceFocusId: null,
  invoiceFocusTick: 0
});

export function goTab(tab) {
  bizNav.tab = tab;
}

export function openOrder(id) {
  bizNav.tab = 'purchase';
  bizNav.orderFocusId = id;
  bizNav.orderFocusTick += 1;
}

export function newOrder() {
  bizNav.tab = 'purchase';
  bizNav.orderCreateTick += 1;
}

export function openInvoice(id) {
  bizNav.tab = 'ap';
  bizNav.invoiceFocusId = id;
  bizNav.invoiceFocusTick += 1;
}

/** 右侧 Agent 停靠栏：三态 + 当前页签 + 待预填目标。 */
export const agentDock = reactive({
  mode: 'normal',
  tab: 'chat',
  pendingTarget: ''
});

export function askAgent(targetRef) {
  if (agentDock.mode === 'collapsed') agentDock.mode = 'normal';
  agentDock.tab = 'track';
  // 先清空、下一帧再赋值，保证连续追踪同一单号也能触发 TrackView 的 watch
  agentDock.pendingTarget = '';
  nextTick(() => {
    agentDock.pendingTarget = String(targetRef || '');
  });
}

export function toggleDock(mode) {
  agentDock.mode = agentDock.mode === mode ? 'normal' : mode;
}

/** 取出并清空待打开的采购单，避免视图重新挂载时重复打开。 */
export function takeOrderFocus() {
  const id = bizNav.orderFocusId;
  bizNav.orderFocusId = null;
  return id;
}

/** 取出并清空待打开的新建采购单意图。 */
export function takeOrderCreate() {
  if (!bizNav.orderCreateTick) return false;
  bizNav.orderCreateTick = 0;
  return true;
}

/** 取出并清空待打开的应付发票。 */
export function takeInvoiceFocus() {
  const id = bizNav.invoiceFocusId;
  bizNav.invoiceFocusId = null;
  return id;
}
