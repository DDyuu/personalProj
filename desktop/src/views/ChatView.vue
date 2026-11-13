<template>
  <div class="chat" :class="{ compact }">
    <main class="chat-body">
      <section class="ask-panel">
        <div class="ask-top">
          <div>
            <p class="kicker">Ask in business language</p>
            <h2>这次想查什么？</h2>
          </div>
          <span class="ask-badge">NL2SQL · READ ONLY</span>
        </div>

        <div class="ask">
          <el-input v-model="question" size="large"
                    placeholder="例如：上个月库存周转率最差的五个物料"
                    @keyup.enter="submit" />
          <el-button type="primary" size="large" :loading="loading" @click="submit">
            提问
          </el-button>
        </div>

        <div class="chip-row">
          <button v-for="item in suggestions" :key="item" type="button"
                  class="chip" @click="askSuggestion(item)">{{ item }}</button>
        </div>

        <p v-if="loading" class="ask-progress">
          <span class="ask-progress-dot"></span>{{ stageText }}
        </p>

        <p class="ask-foot">
          查询不会直接访问业务表；语义层自动召回视图，并在执行前注入行级权限。
        </p>
      </section>

      <p v-if="error" class="error-text">{{ error }}</p>

      <section v-if="result" class="panel result-panel">
        <div class="panel-head">
          <div>
            <p class="kicker">Query result</p>
            <h3 class="panel-title">{{ result.question || '查询结果' }}</h3>
          </div>
          <div class="result-tags">
            <el-tag v-if="result.tables && result.tables.length" size="small" effect="plain">
              {{ result.tables.join(' · ') }}
            </el-tag>
            <el-tag size="small" effect="plain">
              {{ result.rows ? result.rows.length : 0 }} 行
            </el-tag>
            <el-tag v-if="result.retries" type="warning" size="small">
              重试 {{ result.retries }} 次
            </el-tag>
          </div>
        </div>

        <div v-if="result.notes && result.notes.length" class="notes">
          <p v-for="note in result.notes" :key="note">
            <span>口径</span>{{ note }}
          </p>
        </div>

        <el-alert v-if="result.error" type="error" :title="result.error" :closable="false" />

        <div v-if="result.sql" class="sql-block">
          <div class="sql-head">
            <span>Generated SQL</span>
            <button type="button" @click="copySql">{{ copied ? '已复制' : '复制' }}</button>
          </div>
          <pre class="code-block">{{ result.sql }}</pre>
        </div>

        <el-table v-if="result.rows && result.rows.length"
                  :data="result.rows" border stripe max-height="460">
          <el-table-column v-for="col in result.columns" :key="col" :prop="col" :label="col" />
        </el-table>
        <div v-else-if="!result.error" class="empty-state">
          没有查到数据。可以换一个时间范围或业务对象再试。
        </div>
      </section>

      <section v-if="!result && !loading" class="idle-strip">
        <div><span>01</span>自动召回语义视图</div>
        <div><span>02</span>SQL 守卫与敏感列裁剪</div>
        <div><span>03</span>行级权限注入后执行</div>
      </section>
    </main>
  </div>
</template>

<script setup>
import { onUnmounted, ref } from 'vue';
import { ElMessage } from 'element-plus';
import { ask } from '../api';

const props = defineProps({
  session: { type: Object, required: true },
  compact: { type: Boolean, default: false }
});

const suggestions = [
  '上个月库存周转率最差的五个物料',
  '哪些采购单已经逾期但还没收货',
  '本月采购金额最高的供应商'
];

const question = ref('');
const loading = ref(false);
const error = ref('');
const result = ref(null);
const copied = ref(false);
const stageText = ref('');
let stageTimer = null;

const STAGE_TEXTS = [
  '正在理解问题…',
  '正在召回语义视图…',
  '正在生成并校验查询…',
  '正在执行查询…',
  '正在整理结果…'
];

function startStages() {
  let index = 0;
  stageText.value = STAGE_TEXTS[0];
  stageTimer = setInterval(() => {
    index = Math.min(index + 1, STAGE_TEXTS.length - 1);
    stageText.value = STAGE_TEXTS[index];
  }, 1200);
}

function stopStages() {
  if (stageTimer) {
    clearInterval(stageTimer);
    stageTimer = null;
  }
  stageText.value = '';
}

onUnmounted(stopStages);

async function askSuggestion(text) {
  question.value = text;
  await submit();
}

async function submit() {
  if (!question.value.trim() || loading.value) return;
  loading.value = true;
  error.value = '';
  result.value = null;
  copied.value = false;
  startStages();
  try {
    result.value = await ask(props.session.token, question.value);
  } catch (e) {
    error.value = e.message;
  } finally {
    stopStages();
    loading.value = false;
  }
}

async function copySql() {
  try {
    await navigator.clipboard.writeText(result.value?.sql || '');
    copied.value = true;
    ElMessage.success('SQL 已复制');
    setTimeout(() => { copied.value = false; }, 2000);
  } catch {
    ElMessage.error('复制失败，请手动选择文本');
  }
}
</script>

<style scoped>
.chat {
  height: 100%;
  overflow: auto;
}

.chat-body {
  width: 100%;
  max-width: 1280px;
  margin: 0 auto;
  padding: 28px 30px 52px;
}

.chat-body > * + * {
  margin-top: 18px;
}

.ask-panel {
  position: relative;
  padding: 28px 30px 24px;
  border: 1px solid var(--line);
  border-radius: var(--radius-lg);
  background:
    linear-gradient(135deg, rgba(255, 253, 248, 0.97), rgba(247, 242, 232, 0.9));
  box-shadow: var(--shadow);
  overflow: hidden;
}

.ask-panel::after {
  content: "SQL";
  position: absolute;
  right: -8px;
  bottom: -54px;
  color: rgba(177, 90, 42, 0.055);
  font-family: var(--font-display);
  font-size: 170px;
  font-weight: 700;
  letter-spacing: -0.05em;
  line-height: 1;
  pointer-events: none;
}

.ask-top {
  position: relative;
  z-index: 1;
  display: flex;
  justify-content: space-between;
  align-items: flex-start;
  gap: 18px;
}

.ask-top h2 {
  margin: 8px 0 0;
  font-size: 30px;
  line-height: 1.1;
}

.ask-badge {
  flex: 0 0 auto;
  padding: 6px 10px;
  border: 1px solid rgba(177, 90, 42, 0.28);
  border-radius: 999px;
  background: var(--accent-soft);
  color: var(--accent-deep);
  font-family: var(--font-mono);
  font-size: 9.5px;
  letter-spacing: 0.12em;
}

.ask {
  position: relative;
  z-index: 1;
  display: flex;
  gap: 10px;
  margin-top: 22px;
}

.ask :deep(.el-input) {
  flex: 1;
}

.ask :deep(.el-input__wrapper) {
  min-height: 46px;
  background: var(--surface-raised);
}

.ask .el-button {
  min-width: 108px;
  height: 46px;
}

.chip-row {
  position: relative;
  z-index: 1;
  margin-top: 14px;
}

.ask-foot {
  position: relative;
  z-index: 1;
  margin: 18px 0 0;
  padding-top: 14px;
  border-top: 1px dashed var(--line);
  color: var(--muted);
  font-size: 11.5px;
}

.result-panel {
  animation: rise-in 320ms cubic-bezier(0.22, 1, 0.36, 1) both;
}

.result-tags {
  display: flex;
  flex-wrap: wrap;
  justify-content: flex-end;
  gap: 6px;
}

.notes {
  display: flex;
  flex-direction: column;
  gap: 6px;
  padding: 2px 0;
}

.notes p {
  display: flex;
  gap: 10px;
  margin: 0;
  color: var(--text-soft);
  font-size: 12.5px;
}

.notes span {
  flex: 0 0 auto;
  padding: 1px 7px;
  border-radius: 4px;
  background: var(--accent-soft);
  color: var(--accent-deep);
  font-family: var(--font-mono);
  font-size: 9.5px;
  letter-spacing: 0.08em;
  line-height: 1.8;
}

.sql-block {
  display: flex;
  flex-direction: column;
  gap: 0;
  border: 1px solid rgba(29, 34, 26, 0.55);
  border-radius: 11px;
  overflow: hidden;
}

.sql-head {
  display: flex;
  justify-content: space-between;
  align-items: center;
  padding: 8px 14px;
  background: #171a15;
  color: rgba(255, 250, 242, 0.55);
  font-family: var(--font-mono);
  font-size: 9.5px;
  letter-spacing: 0.14em;
  text-transform: uppercase;
}

.sql-head button {
  padding: 3px 9px;
  border: 1px solid rgba(255, 250, 242, 0.18);
  border-radius: 999px;
  background: transparent;
  color: rgba(255, 250, 242, 0.7);
  font-family: var(--font-body);
  font-size: 10.5px;
  cursor: pointer;
}

.sql-head button:hover {
  border-color: var(--accent);
  color: #f2c4a6;
}

.sql-block .code-block {
  border: none;
  border-radius: 0;
}

.idle-strip {
  display: grid;
  grid-template-columns: repeat(3, 1fr);
  gap: 10px;
}

.idle-strip div {
  display: flex;
  align-items: center;
  gap: 10px;
  padding: 12px 14px;
  border: 1px dashed var(--line-strong);
  border-radius: 11px;
  background: rgba(255, 253, 248, 0.34);
  color: var(--muted);
  font-size: 11.5px;
}

.idle-strip span {
  color: var(--accent);
  font-family: var(--font-mono);
  font-size: 9.5px;
  letter-spacing: 0.1em;
}

@media (max-width: 900px) {
  .chat-body {
    padding: 20px 18px 40px;
  }

  .ask-panel {
    padding: 22px 20px 20px;
  }

  .ask-top h2 {
    font-size: 24px;
  }

  .ask-badge {
    display: none;
  }

  .idle-strip {
    grid-template-columns: 1fr;
  }
}

@media (max-width: 640px) {
  .ask {
    flex-direction: column;
  }

  .ask .el-button {
    width: 100%;
  }
}
.ask-progress {
  display: flex;
  align-items: center;
  gap: 8px;
  margin: 14px 0 0;
  color: var(--muted);
  font-size: 12px;
}

.ask-progress-dot {
  width: 6px;
  height: 6px;
  border-radius: 50%;
  background: var(--accent);
  animation: soft-pulse 1.2s ease-in-out infinite;
}

/* 停靠栏内的紧凑模式 */
.chat.compact .chat-body {
  padding: 14px 12px 28px;
}

.chat.compact .chat-body > * + * {
  margin-top: 12px;
}

.chat.compact .ask-panel {
  padding: 16px 14px 14px;
  border-radius: var(--radius);
}

.chat.compact .ask-panel h2 {
  font-size: 18px;
}

.chat.compact .ask {
  flex-direction: column;
  align-items: stretch;
}

.chat.compact .idle-strip {
  display: none;
}
</style>
