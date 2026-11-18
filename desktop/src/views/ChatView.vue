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

        <el-table v-if="hasRows && !isWideTable"
                  :data="result.rows" border stripe max-height="460">
          <el-table-column v-for="col in result.columns" :key="col" :prop="col" :label="col" />
        </el-table>
        <button v-else-if="hasRows" type="button" class="result-table-card"
                @click="tablePreviewVisible = true">
          <span class="result-table-label">结果表格</span>
          <span class="result-table-meta">
            {{ result.rows.length }} 行 × {{ result.columns.length }} 列
          </span>
          <span class="result-table-action">全屏查看</span>
        </button>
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

    <!-- 宽表不在停靠栏内挤压：点击入口后全屏查看全部列；虚拟滚动避免大结果集卡顿 -->
    <TablePreviewDialog v-model="tablePreviewVisible" title="查询结果 · 全表预览"
                        :subtitle="result?.question || ''"
                        :count="result?.rows?.length || 0">
      <div class="virtual-table preview-table-wrap">
        <el-auto-resizer>
          <template #default="{ height: innerHeight, width }">
            <el-table-v2 :columns="previewColumns(width)" :data="previewRows"
                         :width="width" :height="innerHeight"
                         :row-height="40" :header-height="40" :cache="12"
                         fixed row-key="__rowKey" />
          </template>
        </el-auto-resizer>
      </div>
    </TablePreviewDialog>
  </div>
</template>

<script setup>
import { computed, h, onUnmounted, ref } from 'vue';
import { ElMessage } from 'element-plus';
import { ask } from '../api';
import TablePreviewDialog from '../components/TablePreviewDialog.vue';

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
const tablePreviewVisible = ref(false);
let stageTimer = null;

// 停靠栏宽度有限：超过 3 列的表格改为全屏预览，避免聊天区横向滚动
const WIDE_TABLE_COLS = 4;
const hasRows = computed(() => Boolean(result.value?.rows?.length));
const isWideTable = computed(
  () => (result.value?.columns?.length || 0) >= WIDE_TABLE_COLS
);

// NL2SQL 结果没有稳定主键，注入行号供虚拟滚动做 key
const previewRows = computed(() => (result.value?.rows || []).map(
  (row, index) => ({ ...row, __rowKey: index })
));

/** 全屏预览的列：动态列等分可用宽度，最小 140px，超出时横向滚动 */
function previewColumns(width) {
  const cols = result.value?.columns || [];
  if (!cols.length) return [];
  const columnWidth = Math.max(140, Math.floor((width || 0) / cols.length));
  return cols.map((col) => ({
    key: col,
    dataKey: col,
    title: col,
    width: columnWidth,
    cellRenderer: ({ cellData }) => {
      const text = cellData === null || cellData === undefined || cellData === ''
        ? '—' : String(cellData);
      return h('span', {
        title: text,
        style: {
          display: 'block',
          overflow: 'hidden',
          textOverflow: 'ellipsis',
          whiteSpace: 'nowrap'
        }
      }, text);
    }
  }));
}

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
  padding: 26px 28px 22px;
  border: 1px solid var(--line);
  border-radius: var(--radius-lg);
  background: var(--surface);
  box-shadow: var(--shadow-sm);
  overflow: hidden;
}

.ask-panel::after {
  content: "";
  position: absolute;
  top: 0;
  left: 28px;
  right: 28px;
  height: 2px;
  background: var(--accent);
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
  font-size: 28px;
  line-height: 1.12;
}

.ask-badge {
  flex: 0 0 auto;
  padding: 5px 9px;
  border: 1px solid rgba(30, 64, 175, 0.22);
  border-radius: 5px;
  background: rgba(30, 64, 175, 0.06);
  color: var(--accent-deep);
  font-family: var(--font-mono);
  font-size: 9px;
  letter-spacing: 0.1em;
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

/* 宽表入口：不在停靠栏内渲染表格，点开后全屏查看 */
.result-table-card {
  display: flex;
  align-items: center;
  gap: 10px;
  width: 100%;
  padding: 11px 14px;
  border: 1px solid var(--line);
  border-radius: 8px;
  background: rgba(15, 23, 42, 0.03);
  color: var(--text-soft);
  font-family: var(--font-body);
  font-size: 12.5px;
  text-align: left;
  cursor: pointer;
  transition: border-color 160ms ease, background-color 160ms ease;
}

.result-table-card:hover {
  border-color: rgba(30, 64, 175, 0.35);
  background: rgba(30, 64, 175, 0.05);
}

.result-table-label {
  color: var(--text);
  font-weight: 600;
}

.result-table-meta {
  color: var(--muted);
  font-family: var(--font-mono);
  font-size: 10.5px;
}

.result-table-action {
  margin-left: auto;
  color: var(--accent-deep);
  font-size: 11.5px;
}

/* 全屏预览里的虚拟表格：占满弹层剩余高度 */
.preview-table-wrap {
  height: calc(100vh - 230px);
}

/* 恢复虚拟表格的滚动条，列多 / 行多时能看出可以滚动 */
.preview-table-wrap :deep(.el-vl__horizontal),
.preview-table-wrap :deep(.el-vl__vertical) {
  display: block;
}

.notes {
  display: flex;
  flex-direction: column;
  gap: 6px;
  padding: 2px 0;
}

.notes p {
  display: flex;
  /* 口径说明可能是多行，标签在整行内垂直居中 */
  align-items: center;
  gap: 10px;
  margin: 0;
  color: var(--text-soft);
  font-size: 12.5px;
}

.notes span {
  flex: 0 0 auto;
  display: inline-flex;
  align-items: center;
  justify-content: center;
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
  border: 1px solid var(--ink-800);
  border-radius: 8px;
  overflow: hidden;
}

.sql-head {
  display: flex;
  justify-content: space-between;
  align-items: center;
  padding: 8px 14px;
  background: var(--ink-900);
  color: rgba(226, 232, 240, 0.6);
  font-family: var(--font-mono);
  font-size: 9px;
  letter-spacing: 0.12em;
  text-transform: uppercase;
}

.sql-head button {
  padding: 3px 9px;
  border: 1px solid rgba(226, 232, 240, 0.2);
  border-radius: 4px;
  background: transparent;
  color: rgba(226, 232, 240, 0.75);
  font-family: var(--font-body);
  font-size: 10.5px;
  cursor: pointer;
}

.sql-head button:hover {
  border-color: #93c5fd;
  color: #bfdbfe;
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
  border-radius: 8px;
  background: var(--surface);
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
