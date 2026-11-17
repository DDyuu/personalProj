<template>
  <div class="track biz-page" :class="{ compact }">
    <section class="panel">
      <div class="panel-head">
        <div class="step-head">
          <span class="step-no">01</span>
          <div>
            <h3 class="panel-title">发起追踪</h3>
            <p class="panel-sub">输入业务问题，或直接给出 PO / GRN / 物料编号。</p>
          </div>
        </div>
        <el-tag size="small" effect="plain">READ ONLY</el-tag>
      </div>

      <div class="track-form">
        <el-input v-model="intent" size="large"
                  placeholder="例如：PO-2024-0157 为什么还没入库？" />
        <el-input v-model="targetRef" size="large"
                  placeholder="目标单号 (PO-/GRN-/MAT-...)" clearable />
        <el-button type="primary" size="large" :loading="loading" @click="submit">
          开始追踪
        </el-button>
      </div>
      <p class="form-note">
        追踪只读取语义视图；工具调用、耗时与结果都会记录到同一轮审计。
      </p>
      <TaskStatus :active="loading" text="正在追踪单据链路，查询采购、收货与库存…" />
    </section>

    <section v-if="!result && !loading" class="idle-flow">
      <div class="flow-step">
        <span>01</span>
        <div>
          <strong>识别目标</strong>
          <small>从意图或单号定位业务对象</small>
        </div>
      </div>
      <i></i>
      <div class="flow-step">
        <span>02</span>
        <div>
          <strong>工具取证</strong>
          <small>采购、收货、库存、流水逐项查询</small>
        </div>
      </div>
      <i></i>
      <div class="flow-step">
        <span>03</span>
        <div>
          <strong>生成报告</strong>
          <small>时间线、阻断点与下一步动作</small>
        </div>
      </div>
    </section>

    <el-alert v-if="error" type="error" :title="error" :closable="false" />

    <template v-if="result">
      <section class="panel report-panel">
        <div class="panel-head">
          <div>
            <p class="kicker">Trace report</p>
            <h3 class="panel-title">追踪报告</h3>
          </div>
          <div class="head-right">
            <span v-if="result.target" class="target mono">
              {{ result.target.type }} · {{ result.target.ref }}
            </span>
            <el-tag :type="statusTagType(result.status)" size="large">
              {{ statusLabel(result.status) }}
            </el-tag>
          </div>
        </div>

        <div class="metric-grid">
          <div class="metric">
            <span class="metric-label">执行步骤</span>
            <strong class="metric-value">{{ summary.steps }}</strong>
            <span class="metric-note">图内推理步数</span>
          </div>
          <div class="metric">
            <span class="metric-label">工具调用</span>
            <strong class="metric-value">{{ summary.tools }}</strong>
            <span class="metric-note">只读查询次数</span>
          </div>
          <div class="metric" :class="{ danger: summary.blockers > 0, success: summary.blockers === 0 }">
            <span class="metric-label">阻断点</span>
            <strong class="metric-value">{{ summary.blockers }}</strong>
            <span class="metric-note">{{ summary.blockers > 0 ? '需要人工处理' : '链路顺畅' }}</span>
          </div>
          <div class="metric">
            <span class="metric-label">时间线</span>
            <strong class="metric-value">{{ summary.timeline }}</strong>
            <span class="metric-note">关键业务事件</span>
          </div>
        </div>

        <el-alert
          v-if="result.blockers && result.blockers.length"
          type="error" :closable="false" show-icon
          :title="`共 ${result.blockers.length} 个阻断点`">
          <div v-for="(b, i) in result.blockers" :key="i" class="blocker-line">
            <strong>{{ b.step }}</strong>：{{ b.detail }}
          </div>
        </el-alert>

        <div v-if="result.next_actions && result.next_actions.length" class="next">
          <span class="next-label">建议动作</span>
          <div class="chip-row">
            <el-tag v-for="(a, i) in result.next_actions" :key="i" type="warning"
                    effect="plain">{{ a }}</el-tag>
          </div>
        </div>
      </section>

      <section class="panel">
        <div class="panel-head">
          <div class="step-head">
            <span class="step-no">02</span>
            <div>
              <h3 class="panel-title">时间线</h3>
              <p class="panel-sub">按业务对象回溯关键节点。</p>
            </div>
          </div>
        </div>
        <el-timeline v-if="result.timeline && result.timeline.length">
          <el-timeline-item
            v-for="(ev, i) in result.timeline" :key="i"
            :timestamp="ev.time" placement="top">
            {{ ev.event }}
            <span v-if="ev.source" class="src">（{{ ev.source }}）</span>
          </el-timeline-item>
        </el-timeline>
        <div v-else class="empty-state">没有时间线事件</div>
      </section>

      <section class="panel">
        <div class="panel-head">
          <div class="step-head">
            <span class="step-no">03</span>
            <div>
              <h3 class="panel-title">工具调用过程</h3>
              <p class="panel-sub">每一次查询都可回放到具体参数与结果。</p>
            </div>
          </div>
        </div>
        <el-table v-if="result.tool_call_history && result.tool_call_history.length"
                  :data="result.tool_call_history" border size="small">
          <el-table-column prop="step" label="#" width="60" />
          <el-table-column prop="tool" label="工具" width="180" />
          <el-table-column label="参数" min-width="280">
            <template #default="{ row }">
              <el-collapse>
                <el-collapse-item title="展开参数" :name="'a' + row.step">
                  <pre class="args">{{ formatArgs(row.args) }}</pre>
                </el-collapse-item>
              </el-collapse>
            </template>
          </el-table-column>
          <el-table-column label="结果" width="100">
            <template #default="{ row }">
              <el-tag :type="row.ok ? 'success' : 'danger'" size="small" effect="light">
                {{ row.ok ? 'ok' : 'fail' }}
              </el-tag>
            </template>
          </el-table-column>
          <el-table-column prop="duration_ms" label="耗时(ms)" width="110" />
        </el-table>
        <div v-else class="empty-state">没有工具调用记录</div>
      </section>

      <section v-if="candidates.length" class="panel ambiguous-panel">
        <div class="panel-head">
          <div>
            <p class="kicker">Ambiguous target</p>
            <h3 class="panel-title">存在歧义，请选择正确目标</h3>
            <p class="panel-sub">系统找到多个可能的业务对象，确认后再继续追踪。</p>
          </div>
        </div>
        <el-radio-group v-model="chosenCandidate" class="candidate-list">
          <el-radio v-for="(c, i) in candidates" :key="i" :label="c" border>
            {{ c }}
          </el-radio>
        </el-radio-group>
        <div>
          <el-button type="primary" :disabled="!chosenCandidate" @click="retryWithCandidate">
            按此目标重新追踪
          </el-button>
        </div>
      </section>
    </template>
  </div>
</template>

<script setup>
import { computed, ref, watch } from 'vue';
import { trackIntent } from '../api';
import TaskStatus from '../components/TaskStatus.vue';

const props = defineProps({
  session: { type: Object, required: true },
  compact: { type: Boolean, default: false },
  prefill: { type: String, default: '' }
});

const intent = ref('');
const targetRef = ref('');
const loading = ref(false);
const error = ref('');
const result = ref(null);
const chosenCandidate = ref('');

const candidates = computed(() => {
  const r = result.value;
  if (!r) return [];
  if (Array.isArray(r.candidates)) return r.candidates;
  if (Array.isArray(r.ambiguous_candidates)) return r.ambiguous_candidates;
  return [];
});

const summary = computed(() => {
  const r = result.value || {};
  return {
    steps: r.steps ?? 0,
    tools: (r.tool_call_history || []).length,
    blockers: (r.blockers || []).length,
    timeline: (r.timeline || []).length
  };
});

function statusTagType(s) {
  switch (s) {
    case 'traced': return 'success';
    case 'partial': return 'warning';
    case 'unresolved': return 'danger';
    case 'ambiguous': return 'info';
    default: return '';
  }
}

function statusLabel(s) {
  switch (s) {
    case 'traced': return '已追踪';
    case 'partial': return '部分完成';
    case 'unresolved': return '未解决';
    case 'ambiguous': return '存在歧义';
    default: return s || '—';
  }
}

function formatArgs(args) {
  if (args == null) return '';
  if (typeof args === 'string') return args;
  try { return JSON.stringify(args, null, 2); } catch { return String(args); }
}

async function doTrack(intentValue, refValue) {
  loading.value = true;
  error.value = '';
  result.value = null;
  chosenCandidate.value = '';
  try {
    result.value = await trackIntent(props.session.token, intentValue, refValue || null);
  } catch (e) {
    error.value = e.message;
  } finally {
    loading.value = false;
  }
}

function submit() {
  if (!intent.value.trim()) {
    error.value = '请输入追踪意图';
    return;
  }
  doTrack(intent.value.trim(), targetRef.value.trim());
}

// 工作台 / 业务页「问 Agent」时把目标单号预填到追踪输入框
watch(() => props.prefill, (value) => {
  if (value) targetRef.value = value;
}, { immediate: true });

function retryWithCandidate() {
  if (!chosenCandidate.value) return;
  targetRef.value = chosenCandidate.value;
  doTrack(intent.value.trim(), chosenCandidate.value);
}
</script>

<style scoped>
.track {
  height: 100%;
  overflow: auto;
}

.track-form {
  display: grid;
  grid-template-columns: minmax(0, 1fr) 260px auto;
  gap: 10px;
}

.track-form :deep(.el-input__wrapper) {
  min-height: 44px;
  background: var(--surface-raised);
}

.track-form .el-button {
  height: 44px;
  min-width: 108px;
}

.form-note {
  margin: 0;
  padding-top: 12px;
  border-top: 1px dashed var(--line);
  color: var(--muted);
  font-size: 11.5px;
}

.idle-flow {
  display: flex;
  align-items: center;
  gap: 14px;
  padding: 20px 22px;
  border: 1px dashed var(--line-strong);
  border-radius: var(--radius);
  background: rgba(255, 253, 248, 0.34);
}

.flow-step {
  display: flex;
  align-items: center;
  gap: 12px;
  flex: 1;
}

.flow-step > span {
  width: 28px;
  height: 28px;
  flex: 0 0 28px;
  display: grid;
  place-items: center;
  border: 1px solid rgba(30, 64, 175, 0.28);
  border-radius: 6px;
  color: var(--accent);
  font-family: var(--font-mono);
  font-size: 9.5px;
}

.flow-step strong {
  display: block;
  font-family: var(--font-display);
  font-size: 15px;
  font-weight: 600;
}

.flow-step small {
  display: block;
  margin-top: 3px;
  color: var(--muted);
  font-size: 11.5px;
}

.idle-flow > i {
  width: 28px;
  height: 1px;
  flex: 0 0 28px;
  background: var(--line-strong);
}

.report-panel {
  animation: rise-in 320ms cubic-bezier(0.22, 1, 0.36, 1) both;
}

.head-right {
  display: flex;
  align-items: center;
  gap: 12px;
}

.target {
  color: var(--muted);
  font-size: 11.5px;
}

.next {
  display: flex;
  align-items: flex-start;
  gap: 14px;
  padding-top: 12px;
  border-top: 1px dashed var(--line);
}

/* 建议动作可能很长：允许换行，避免 el-tag 不换行把面板撑出横向滚动 */
.next .chip-row {
  flex: 1;
  min-width: 0;
}

.next .chip-row :deep(.el-tag) {
  max-width: 100%;
  height: auto;
  padding: 5px 10px;
  white-space: normal;
  line-height: 1.5;
}

.next-label {
  flex: 0 0 auto;
  padding-top: 4px;
  color: var(--muted);
  font-family: var(--font-mono);
  font-size: 9.5px;
  letter-spacing: 0.1em;
  text-transform: uppercase;
}

.blocker-line {
  margin-top: 4px;
  font-size: 13px;
}

.src {
  color: var(--muted);
  font-size: 12px;
}

.args {
  margin: 0;
  padding: 8px 10px;
  border-radius: 6px;
  background: rgba(15, 23, 42, 0.045);
  color: var(--text-soft);
  font-family: var(--font-mono);
  font-size: 11px;
  white-space: pre-wrap;
  word-break: break-all;
}

.candidate-list {
  display: flex;
  flex-direction: column;
  align-items: flex-start;
  gap: 8px;
}

.candidate-list :deep(.el-radio) {
  height: auto;
  margin-right: 0;
  padding: 9px 14px;
  border-radius: 9px;
}

@media (max-width: 900px) {
  .track {
    padding: 20px 18px 40px;
  }

  .track-form {
    grid-template-columns: 1fr;
  }

  .head-right {
    flex-direction: column;
    align-items: flex-end;
  }

  .idle-flow {
    flex-direction: column;
    align-items: stretch;
    gap: 12px;
  }

  .idle-flow > i {
    width: 1px;
    height: 18px;
    margin-left: 14px;
  }
}

/* 停靠栏内的紧凑模式 */
.track.compact {
  padding: 14px 12px 28px;
}

.track.compact .track-form {
  grid-template-columns: 1fr;
}

.track.compact .idle-flow {
  display: none;
}

.track.compact .form-note {
  display: none;
}
</style>
