<template>
  <div class="entry-chat">
    <main ref="scrollBox" class="entry-body">
      <el-alert v-if="error" type="error" :title="error" :closable="false" />

      <section v-if="!messages.length" class="intro">
        <div class="intro-top">
          <p class="kicker">Identify, ask, confirm</p>
          <span class="intro-badge">HUMAN IN THE LOOP</span>
        </div>
        <h2>先识别，再追问，<br />最后由你确认。</h2>
        <p class="intro-lead">
          上传或粘贴送货单，我会先识别字段，再逐项追问缺失或歧义信息；
          补全后生成待确认草稿，只有你点击确认才会写入业务数据。
        </p>
        <div class="flow">
          <span>识别</span><i></i>
          <span>追问</span><i></i>
          <span>草稿</span><i></i>
          <span>确认</span>
        </div>
      </section>

      <div v-for="(message, index) in messages" :key="index"
           class="msg" :class="message.role">
        <span class="msg-avatar">{{ message.role === 'user' ? '你' : 'AI' }}</span>
        <div class="bubble-wrap">
          <span class="msg-role">
            {{ message.role === 'user' ? '你' : '录入助手 · 待确认' }}
          </span>
          <div class="bubble">
            <MarkdownView v-if="message.role === 'assistant'" :content="message.text" />
            <div v-else class="text">{{ message.text }}</div>
          </div>
        </div>
      </div>

      <div v-if="loading" class="msg assistant">
        <span class="msg-avatar">AI</span>
        <div class="bubble-wrap">
          <span class="msg-role">录入助手 · 待确认</span>
          <div class="bubble thinking">
            <span></span><span></span><span></span>
            {{ streamStage || '正在识别与校验' }}
          </div>
        </div>
      </div>

      <section v-if="questions.length" class="question-card">
        <div class="card-head">
          <div>
            <p class="kicker">Missing fields</p>
            <h4>待确认信息</h4>
          </div>
          <span class="card-count">{{ questions.length }} 项</span>
        </div>

        <div class="question-grid">
          <div v-for="question in questions" :key="question.id"
               class="question" :class="{ wide: question.kind === 'textarea' }">
            <label>{{ question.prompt }}</label>
            <el-input v-if="question.kind === 'text'"
                      v-model="answers[question.id]" :placeholder="question.placeholder || ''" />
            <el-input v-else-if="question.kind === 'textarea'"
                      v-model="answers[question.id]" type="textarea" :rows="3"
                      :placeholder="question.placeholder || ''" />
            <el-input-number v-else-if="question.kind === 'number'"
                             v-model="answers[question.id]" :min="0" :precision="3"
                             :max="question.max === undefined ? undefined : Number(question.max)"
                             controls-position="right" style="width: 160px" />
            <div v-else-if="question.kind === 'date'" class="date-row">
              <el-date-picker v-model="answers[question.id]" type="date"
                              value-format="YYYY-MM-DD" placeholder="选择日期"
                              style="width: 190px" />
              <el-button link type="primary" @click="answers[question.id] = today">今天</el-button>
            </div>
            <el-select v-else-if="question.kind === 'select'"
                       v-model="answers[question.id]" filterable
                       placeholder="请选择" style="width: 100%; max-width: 280px">
              <el-option v-for="option in question.options || []" :key="option.value"
                         :label="option.label" :value="option.value" />
            </el-select>
          </div>
        </div>

        <div class="card-actions">
          <el-button type="primary" :loading="loading" @click="submitAnswers">
            提交信息
          </el-button>
        </div>
      </section>

      <section v-if="draft && !questions.length" class="draft-card">
        <div class="card-head">
          <div>
            <p class="kicker">Draft preview</p>
            <h4>草稿预览</h4>
          </div>
          <el-tag v-if="actionId" type="warning" size="small">
            待确认动作 #{{ actionId }}
          </el-tag>
        </div>

        <el-descriptions :column="4" border size="small">
          <el-descriptions-item label="采购单">{{ draft.poNo }}</el-descriptions-item>
          <el-descriptions-item label="供应商">{{ draft.supplierName }}</el-descriptions-item>
          <el-descriptions-item label="收货日期">{{ draft.receiptDate }}</el-descriptions-item>
          <el-descriptions-item label="仓库">
            {{ draft.warehouseCode || draft.warehouseName || '未识别' }}
          </el-descriptions-item>
        </el-descriptions>

        <el-alert v-if="draft.blockers" type="error" :closable="false"
                  :title="`存在 ${draft.blockers} 个阻断项`" />
        <el-alert v-for="issue in draft.headerIssues || []" :key="issue.code"
                  :type="issue.severity === 'block' ? 'error' : 'warning'"
                  :title="issue.message" :closable="false" />

        <el-table :data="draft.lines" size="small" border max-height="320">
          <el-table-column prop="lineNo" label="#" width="50" />
          <el-table-column prop="materialCode" label="物料编码" width="110" />
          <el-table-column prop="materialName" label="物料名称" min-width="150" />
          <el-table-column prop="qty" label="数量" width="90" />
          <el-table-column prop="unitPrice" label="单价" width="90" />
          <el-table-column prop="batchNo" label="批次号" width="170" />
          <el-table-column prop="remainingQty" label="剩余可收" width="100" />
          <el-table-column label="级别" width="80">
            <template #default="{ row }">
              <el-tag :type="tagType(row.level)" size="small">{{ row.level }}</el-tag>
            </template>
          </el-table-column>
          <el-table-column label="说明" min-width="180">
            <template #default="{ row }">{{ issuesText(row) }}</template>
          </el-table-column>
        </el-table>

        <div v-if="actionId && !grn" class="draft-actions">
          <el-button :disabled="approving" @click="reject">驳回</el-button>
          <el-button type="primary" :loading="approving"
                     :disabled="draft.blockers > 0" @click="approve">
            确认生成入库单
          </el-button>
        </div>

        <el-alert v-if="grn" type="success" :closable="false"
                  :title="`已生成 ${grn.grnNo}（草稿），过账后才会写入库存`" />
        <div v-if="grn && !grn.posted" class="draft-actions">
          <el-button type="success" :loading="posting" @click="post">
            过账入库
          </el-button>
        </div>
      </section>
    </main>

    <footer class="composer">
      <div class="composer-inner">
        <el-upload ref="uploadRef" action="#" :auto-upload="false"
                   :show-file-list="false" :on-change="onFileChange"
                   accept=".txt,.md,.csv,.pdf,.png,.jpg,.jpeg">
          <el-button :disabled="loading">上传单据</el-button>
        </el-upload>
        <el-input v-model="pasted" type="textarea" :rows="2"
                  placeholder="或粘贴送货单文本，例如：PO-2026-0001 / 六角螺栓 M8 100"
                  style="flex: 1" />
        <el-button type="primary" :loading="loading" @click="startPasted">开始识别</el-button>
        <el-button v-if="messages.length" @click="reset">重新开始</el-button>
      </div>
      <p class="composer-hint">抽取结果仅生成待确认草稿 · 写操作始终由人确认</p>
    </footer>
  </div>
</template>

<script setup>
import { nextTick, onMounted, ref, watch } from 'vue';
import { ElMessage, ElMessageBox } from 'element-plus';
import {
  approveEntryAction, entryChatStream, postGrn, rejectEntryAction
} from '../api';
import MarkdownView from '../components/MarkdownView.vue';

const props = defineProps({ session: { type: Object, required: true } });

const storageKey = `entry-chat:${props.session.userId}`;
const today = new Date().toISOString().slice(0, 10);

const uploadRef = ref(null);
const scrollBox = ref(null);
const pasted = ref('');
const messages = ref([]);
const questions = ref([]);
const answers = ref({});
const session = ref(null);
const draft = ref(null);
const actionId = ref(null);
const grn = ref(null);
const loading = ref(false);
const streamStage = ref('');
const approving = ref(false);
const posting = ref(false);
const error = ref('');

onMounted(restore);
watch([messages, questions, session, draft, actionId, grn], persist, { deep: true });

function persist() {
  try {
    sessionStorage.setItem(storageKey, JSON.stringify({
      messages: messages.value,
      questions: questions.value,
      answers: answers.value,
      session: session.value,
      draft: draft.value,
      actionId: actionId.value,
      grn: grn.value
    }));
  } catch {
    // 忽略存储配额错误，不影响当前会话
  }
}

function restore() {
  try {
    const raw = sessionStorage.getItem(storageKey);
    if (!raw) return;
    const data = JSON.parse(raw);
    messages.value = data.messages || [];
    questions.value = data.questions || [];
    answers.value = data.answers || {};
    session.value = data.session || null;
    draft.value = data.draft || null;
    actionId.value = data.actionId || null;
    grn.value = data.grn || null;
  } catch {
    sessionStorage.removeItem(storageKey);
  }
}

function reset() {
  messages.value = [];
  questions.value = [];
  answers.value = {};
  session.value = null;
  draft.value = null;
  actionId.value = null;
  grn.value = null;
  pasted.value = '';
  error.value = '';
  sessionStorage.removeItem(storageKey);
}

function tagType(level) {
  if (level === 'block') return 'danger';
  if (level === 'warn') return 'warning';
  if (level === 'info') return 'info';
  return 'success';
}

function issuesText(row) {
  return (row.issues || []).map((item) => item.message).join('；') || '—';
}

function readBase64(file) {
  return new Promise((resolve, reject) => {
    const reader = new FileReader();
    reader.onload = () => {
      const raw = String(reader.result || '');
      resolve(raw.includes(',') ? raw.slice(raw.indexOf(',') + 1) : raw);
    };
    reader.onerror = () => reject(new Error('读取文件失败'));
    reader.readAsDataURL(file);
  });
}

function toBase64Utf8(text) {
  const bytes = new TextEncoder().encode(text);
  let binary = '';
  for (const byte of bytes) binary += String.fromCharCode(byte);
  return btoa(binary);
}

function guessType(name) {
  const lower = (name || '').toLowerCase();
  if (lower.endsWith('.pdf')) return 'application/pdf';
  if (lower.endsWith('.png')) return 'image/png';
  if (lower.endsWith('.jpg') || lower.endsWith('.jpeg')) return 'image/jpeg';
  return 'text/plain';
}

async function onFileChange(uploadFile) {
  const file = uploadFile.raw;
  if (!file) return;
  try {
    const contentBase64 = await readBase64(file);
    await start({
      fileName: file.name,
      contentType: guessType(file.name),
      contentBase64
    }, `上传单据：${file.name}`);
  } catch (e) {
    error.value = e.message;
  } finally {
    uploadRef.value?.clearFiles();
  }
}

async function startPasted() {
  const text = pasted.value.trim();
  if (!text) {
    error.value = '请先粘贴送货单文本';
    return;
  }
  await start({
    fileName: 'pasted.txt',
    contentType: 'text/plain',
    contentBase64: toBase64Utf8(text)
  }, '送货单文本');
}

async function start(payload, label) {
  loading.value = true;
  error.value = '';
  questions.value = [];
  answers.value = {};
  messages.value.push({ role: 'user', text: label });
  try {
    const data = await entryChatStream(props.session.token, {
      action: 'start',
      fileName: payload.fileName,
      contentType: payload.contentType,
      contentBase64: payload.contentBase64
    }, {
      onStage: (event) => {
        streamStage.value = event.message || '';
      }
    });
    applyResponse(data);
  } catch (e) {
    error.value = e.message;
  } finally {
    streamStage.value = '';
    loading.value = false;
    await scrollToBottom();
  }
}

function applyResponse(data) {
  session.value = data.session;
  draft.value = data.draft;
  actionId.value = data.actionId;
  questions.value = data.questions || [];
  answers.value = {};
  messages.value.push({ role: 'assistant', text: data.message });
  pasted.value = '';
}

function answerLabel(question, value) {
  const option = (question.options || []).find((item) => item.value === value);
  return option ? option.label : String(value);
}

async function submitAnswers() {
  for (const question of questions.value) {
    const value = answers.value[question.id];
    if (value === undefined || value === null || value === '') {
      error.value = `请填写：${question.prompt}`;
      return;
    }
  }
  loading.value = true;
  error.value = '';
  const summary = questions.value
    .map((question) => `${question.prompt} ${answerLabel(question, answers.value[question.id])}`)
    .join('；');
  messages.value.push({ role: 'user', text: summary });
  const payload = { ...answers.value };
  questions.value = [];
  try {
    const data = await entryChatStream(props.session.token, {
      action: 'answer',
      session: session.value,
      answers: payload
    }, {
      onStage: (event) => {
        streamStage.value = event.message || '';
      }
    });
    applyResponse(data);
  } catch (e) {
    error.value = e.message;
  } finally {
    streamStage.value = '';
    loading.value = false;
    await scrollToBottom();
  }
}

async function approve() {
  approving.value = true;
  error.value = '';
  try {
    const body = {
      receiptDate: draft.value.receiptDate,
      warehouseId: draft.value.warehouseId,
      lines: draft.value.lines.map((line) => ({
        poLineId: line.poLineId,
        materialId: line.materialId,
        materialCode: line.materialCode,
        qty: Number(line.qty),
        unitPrice: line.unitPrice == null ? null : Number(line.unitPrice),
        batchNo: line.batchNo || null
      }))
    };
    const result = await approveEntryAction(props.session.token, actionId.value, body);
    grn.value = result;
    messages.value.push({
      role: 'assistant',
      text: `已生成入库单 ${result.grnNo}（草稿），过账后才会写入库存。`
    });
    ElMessage.success(`已生成入库单 ${result.grnNo}`);
  } catch (e) {
    error.value = e.message;
  } finally {
    approving.value = false;
    await scrollToBottom();
  }
}

async function reject() {
  try {
    const { value } = await ElMessageBox.prompt('驳回理由', '驳回待确认动作', {
      inputPlaceholder: '例如：数量与实物不符',
      inputValidator: (v) => (v && v.trim() ? true : '请填写理由')
    });
    await rejectEntryAction(props.session.token, actionId.value, value.trim());
    messages.value.push({ role: 'assistant', text: `已驳回：${value.trim()}` });
    actionId.value = null;
    grn.value = null;
    ElMessage.success('已驳回');
  } catch (e) {
    if (e !== 'cancel' && e !== 'close') error.value = e.message;
  } finally {
    await scrollToBottom();
  }
}

async function post() {
  posting.value = true;
  error.value = '';
  try {
    await postGrn(props.session.token, grn.value.grnId);
    grn.value = { ...grn.value, posted: true };
    messages.value.push({ role: 'assistant', text: `入库单 ${grn.value.grnNo} 已过账。` });
    ElMessage.success('过账完成');
  } catch (e) {
    error.value = e.message;
  } finally {
    posting.value = false;
    await scrollToBottom();
  }
}

async function scrollToBottom() {
  await nextTick();
  if (scrollBox.value) {
    scrollBox.value.scrollTop = scrollBox.value.scrollHeight;
  }
}
</script>

<style scoped>
.entry-chat {
  display: flex;
  flex-direction: column;
  height: 100%;
  min-height: 0;
}

.entry-body {
  flex: 1;
  min-height: 0;
  width: 100%;
  max-width: 1180px;
  margin: 0 auto;
  padding: 28px 30px 20px;
  overflow: auto;
}

.entry-body > * + * {
  margin-top: 16px;
}

.intro {
  position: relative;
  padding: 30px 32px 26px;
  border: 1px solid var(--line);
  border-radius: var(--radius-lg);
  background:
    radial-gradient(620px 320px at 92% -18%, rgba(177, 90, 42, 0.12), transparent 62%),
    linear-gradient(135deg, rgba(255, 253, 248, 0.96), rgba(247, 242, 232, 0.9));
  box-shadow: var(--shadow);
  overflow: hidden;
}

.intro::after {
  content: "02";
  position: absolute;
  right: 18px;
  bottom: -58px;
  color: rgba(177, 90, 42, 0.055);
  font-family: var(--font-display);
  font-size: 190px;
  font-weight: 700;
  line-height: 1;
  pointer-events: none;
}

.intro-top {
  position: relative;
  z-index: 1;
  display: flex;
  justify-content: space-between;
  align-items: center;
}

.intro-badge {
  padding: 5px 9px;
  border: 1px solid rgba(63, 107, 79, 0.24);
  border-radius: 999px;
  background: rgba(63, 107, 79, 0.08);
  color: var(--success);
  font-family: var(--font-mono);
  font-size: 9px;
  letter-spacing: 0.12em;
}

.intro h2 {
  position: relative;
  z-index: 1;
  margin: 14px 0 0;
  font-size: clamp(28px, 3vw, 38px);
  line-height: 1.14;
}

.intro-lead {
  position: relative;
  z-index: 1;
  max-width: 640px;
  margin: 14px 0 0;
  color: var(--muted);
  font-size: 13px;
  line-height: 1.85;
}

.flow {
  position: relative;
  z-index: 1;
  display: flex;
  align-items: center;
  gap: 10px;
  margin-top: 22px;
  padding-top: 14px;
  border-top: 1px dashed var(--line);
  color: var(--text-soft);
  font-family: var(--font-mono);
  font-size: 10px;
  letter-spacing: 0.1em;
}

.flow i {
  width: 22px;
  height: 1px;
  background: var(--line-strong);
}

.msg {
  display: flex;
  align-items: flex-start;
  gap: 12px;
  width: 100%;
  max-width: 940px;
  margin-left: auto;
  margin-right: auto;
}

.msg.user {
  flex-direction: row-reverse;
}

.msg-avatar {
  width: 32px;
  height: 32px;
  flex: 0 0 32px;
  display: grid;
  place-items: center;
  margin-top: 18px;
  border-radius: 50%;
  background: var(--ink-800);
  color: #f4e9da;
  font-family: var(--font-display);
  font-size: 11px;
  font-weight: 600;
}

.msg.user .msg-avatar {
  background: var(--accent-soft);
  color: var(--accent-deep);
}

/* 无气泡框后正文上移，头像跟随首行对齐 */
.msg.assistant .msg-avatar {
  margin-top: 6px;
}

.bubble-wrap {
  display: flex;
  flex-direction: column;
  gap: 5px;
  flex: 1;
  min-width: 0;
  max-width: 100%;
}

.msg.user .bubble-wrap {
  flex: 0 1 auto;
  align-items: flex-end;
  max-width: min(76%, 680px);
}

.msg-role {
  color: var(--faint);
  font-family: var(--font-mono);
  font-size: 9px;
  letter-spacing: 0.1em;
  text-transform: uppercase;
}

.bubble {
  padding: 12px 15px;
  border: 1px solid var(--line);
  border-radius: 4px 14px 14px 14px;
  background: rgba(255, 253, 248, 0.88);
  box-shadow: var(--shadow-sm);
  font-size: 13.5px;
  line-height: 1.75;
}

.msg.user .bubble {
  border-color: rgba(177, 90, 42, 0.24);
  border-radius: 14px 4px 14px 14px;
  background: var(--accent-soft);
}

/* AI 回复不使用气泡框，正文直接铺在页面上 */
.msg.assistant .bubble {
  padding: 0;
  border: 0;
  border-radius: 0;
  background: transparent;
  box-shadow: none;
}

.text {
  white-space: pre-wrap;
  word-break: break-word;
}

.thinking {
  display: inline-flex;
  align-items: center;
  gap: 5px;
  color: var(--muted);
}

.thinking span {
  width: 5px;
  height: 5px;
  border-radius: 50%;
  background: var(--accent);
  animation: soft-pulse 1.2s ease-in-out infinite;
}

.thinking span:nth-child(2) { animation-delay: 0.15s; }
.thinking span:nth-child(3) { animation-delay: 0.3s; margin-right: 6px; }

.question-card,
.draft-card {
  width: 100%;
  max-width: 940px;
  margin-left: auto;
  margin-right: auto;
  padding: 20px 22px;
  border: 1px solid var(--line);
  border-radius: var(--radius);
  background: rgba(255, 253, 248, 0.82);
  box-shadow: var(--shadow);
  display: flex;
  flex-direction: column;
  gap: 14px;
}

.draft-card {
  border-color: rgba(177, 90, 42, 0.22);
}

.card-head {
  display: flex;
  justify-content: space-between;
  align-items: flex-start;
  gap: 14px;
}

.card-head h4 {
  margin: 6px 0 0;
  font-size: 19px;
}

.card-count {
  color: var(--muted);
  font-family: var(--font-mono);
  font-size: 10px;
  letter-spacing: 0.08em;
}

.question-card {
  width: fit-content;
  max-width: 940px;
  /* 左边缘对齐消息列，不再居中漂浮 */
  margin-left: max(0px, calc((100% - 940px) / 2));
  margin-right: auto;
}

.question-grid {
  display: grid;
  grid-template-columns: repeat(2, 260px);
  gap: 16px 20px;
}

.question {
  display: flex;
  flex-direction: column;
  gap: 6px;
  min-width: 0;
}

.question.wide {
  grid-column: span 2;
  width: 100%;
}

.question label {
  color: var(--text-soft);
  font-size: 12.5px;
  font-weight: 500;
}

.date-row {
  display: flex;
  align-items: center;
  gap: 10px;
}

.card-actions {
  display: flex;
  justify-content: flex-end;
  gap: 10px;
}

.draft-actions {
  display: flex;
  align-items: center;
  justify-content: flex-end;
  gap: 10px;
}

.composer {
  padding: 14px 30px 12px;
  border-top: 1px solid var(--line);
  background: linear-gradient(180deg, rgba(241, 237, 228, 0.5), var(--paper));
}

.composer-inner {
  display: flex;
  gap: 10px;
  align-items: flex-start;
  width: 100%;
  max-width: 1120px;
  margin: 0 auto;
}

.composer-hint {
  max-width: 1120px;
  margin: 8px auto 0;
  color: var(--faint);
  font-family: var(--font-mono);
  font-size: 9px;
  letter-spacing: 0.08em;
  text-align: center;
}

@media (max-width: 900px) {
  .entry-body {
    padding: 20px 18px 16px;
  }

  .intro {
    padding: 24px 20px 20px;
  }

  .bubble-wrap {
    max-width: calc(100% - 42px);
  }

  .composer {
    padding: 12px 18px 10px;
  }

  .composer-inner {
    flex-wrap: wrap;
  }

  .composer-inner :deep(.el-input) {
    min-width: 100%;
    order: 3;
  }
}
</style>
