<template>
  <div class="track">
    <section class="panel">
      <h3>追踪请求</h3>
      <div class="row">
        <el-input v-model="intent" placeholder="例如：PO-2024-0157 为什么还没入库？"
                  style="flex: 1" />
        <el-input v-model="targetRef" placeholder="目标单号 (PO-/GRN-/MAT-...)"
                  style="width: 260px" clearable />
        <el-button type="primary" :loading="loading" @click="submit">开始追踪</el-button>
      </div>
    </section>

    <el-alert v-if="error" type="error" :title="error" :closable="false" />

    <template v-if="result">
      <section class="panel">
        <div class="head">
          <h3>追踪报告</h3>
          <div class="head-right">
            <span v-if="result.target" class="target">
              目标：{{ result.target.type }} · {{ result.target.ref }}
            </span>
            <el-tag :type="statusTagType(result.status)" size="large">
              {{ statusLabel(result.status) }}
            </el-tag>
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
          <span class="label">建议动作：</span>
          <el-tag v-for="(a, i) in result.next_actions" :key="i" type="warning"
                  effect="plain" style="margin-right: 8px">{{ a }}</el-tag>
        </div>
      </section>

      <section class="panel">
        <h3>时间线</h3>
        <el-timeline v-if="result.timeline && result.timeline.length">
          <el-timeline-item
            v-for="(ev, i) in result.timeline" :key="i"
            :timestamp="ev.time" placement="top">
            {{ ev.event }}
            <span v-if="ev.source" class="src">（{{ ev.source }}）</span>
          </el-timeline-item>
        </el-timeline>
        <p v-else class="empty">没有时间线事件</p>
      </section>

      <section class="panel">
        <h3>工具调用过程</h3>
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
        <p v-else class="empty">没有工具调用记录</p>
      </section>

      <section v-if="candidates.length" class="panel">
        <h3>存在歧义，请选择正确目标后重新追踪</h3>
        <el-radio-group v-model="chosenCandidate">
          <el-radio v-for="(c, i) in candidates" :key="i" :label="c">
            {{ c }}
          </el-radio>
        </el-radio-group>
        <div class="row" style="margin-top: 12px">
          <el-button type="primary" :disabled="!chosenCandidate" @click="retryWithCandidate">
            按此目标重新追踪
          </el-button>
        </div>
      </section>
    </template>
  </div>
</template>

<script setup>
import { computed, ref } from 'vue';
import { trackIntent } from '../api';

const props = defineProps({ session: { type: Object, required: true } });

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

function retryWithCandidate() {
  if (!chosenCandidate.value) return;
  targetRef.value = chosenCandidate.value;
  doTrack(intent.value.trim(), chosenCandidate.value);
}
</script>

<style scoped>
.track { height: 100%; overflow: auto; padding: 20px; display: flex; flex-direction: column; gap: 16px; }
.panel { border: 1px solid #eee; border-radius: 8px; padding: 16px; display: flex; flex-direction: column; gap: 12px; }
.panel h3 { margin: 0; font-size: 15px; }
.row { display: flex; gap: 12px; align-items: center; }
.head { display: flex; justify-content: space-between; align-items: center; }
.head-right { display: flex; align-items: center; gap: 12px; }
.target { color: #555; font-size: 13px; }
.next { display: flex; align-items: center; flex-wrap: wrap; font-size: 13px; }
.next .label { color: #555; margin-right: 8px; }
.blocker-line { margin-top: 4px; font-size: 13px; }
.src { color: #888; font-size: 12px; }
.args { background: #f7f7f8; padding: 8px 12px; border-radius: 6px; white-space: pre-wrap; word-break: break-all; font-size: 12px; margin: 0; }
.empty { color: #888; font-size: 13px; margin: 0; }
</style>
