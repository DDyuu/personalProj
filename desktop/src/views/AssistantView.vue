<template>
  <div class="assistant" :class="{ compact }">
    <main ref="scrollBox" class="assistant-body" @scroll="onBodyScroll">
      <el-alert v-if="error" type="error" :title="error" :closable="false" />

      <section v-if="!messages.length" class="intro">
        <div class="intro-top">
          <p class="kicker">Tools first, answers second</p>
          <span class="intro-badge">READ ONLY</span>
        </div>
        <h2>把问题交给工具，<br />把结论交给你。</h2>
        <p class="intro-lead">
          可以问某张采购单到哪了、库存够不够、供应商是否超期、制度怎么规定。
          助手只做只读查询，不会替你下草稿或过账。
        </p>
        <div class="chip-row">
          <button v-for="item in suggestions" :key="item" type="button"
                  class="chip" @click="askSuggestion(item)">{{ item }}</button>
        </div>
        <div class="intro-rules">
          <span>只读查询</span>
          <span>制度引用</span>
          <span>工具过程可追溯</span>
        </div>
      </section>

      <div class="thread" ref="threadBox">
        <div v-for="(message, index) in messages" :key="index"
             class="msg" :class="message.role">
          <span class="msg-avatar">{{ message.role === 'user' ? '你' : 'AI' }}</span>
          <div class="bubble-wrap">
            <span class="msg-role">
              {{ message.role === 'user' ? '你' : '采购助手 · 只读' }}
            </span>
            <div class="bubble">
              <div v-if="message.streaming && !message.content" class="thinking">
                <span></span><span></span><span></span>
                {{ message.status || '正在连接模型' }}
              </div>
              <MarkdownView v-else-if="message.role === 'assistant'"
                            :content="message.content"
                            :streaming="message.streaming" />
              <div v-else class="text">{{ message.content }}</div>
              <p v-if="message.status" class="tool-status">{{ message.status }}</p>

              <div v-if="message.citations && message.citations.length" class="cites">
                <span class="cites-label">引用</span>
                <el-tag v-for="(cite, ci) in message.citations" :key="ci"
                        size="small" effect="plain">
                  {{ cite.ref }}<template v-if="cite.note"> · {{ cite.note }}</template>
                </el-tag>
              </div>

              <el-collapse v-if="message.toolCalls && message.toolCalls.length"
                           class="trace">
                <el-collapse-item :title="`工具调用 ${message.toolCalls.length} 次`"
                                  :name="'trace-' + index">
                  <div class="trace-list">
                    <div v-for="call in message.toolCalls" :key="call.seq"
                         class="trace-item">
                      <div class="trace-head">
                        <span class="trace-seq">{{ call.seq }}</span>
                        <span class="trace-tool">{{ call.tool }}</span>
                        <el-tag :type="call.ok ? 'success' : 'danger'"
                                size="small" effect="plain">
                          {{ call.ok ? 'ok' : 'fail' }}
                        </el-tag>
                        <span class="trace-time">{{ call.duration_ms }} ms</span>
                      </div>
                      <pre class="args">{{ formatArgs(call.args) }}</pre>
                    </div>
                  </div>
                </el-collapse-item>
              </el-collapse>
            </div>
          </div>
        </div>

        <div v-if="loading && !hasStreamingMessage" class="msg assistant">
          <span class="msg-avatar">AI</span>
          <div class="bubble-wrap">
            <span class="msg-role">采购助手 · 只读</span>
            <div class="bubble thinking">
              <span></span><span></span><span></span>
              正在查询与核对
            </div>
          </div>
        </div>
      </div>
    </main>

    <footer class="composer">
      <div class="composer-inner">
        <el-input v-model="question" :disabled="loading" size="large"
                  placeholder="例如：PO-20241110-001 到哪了？要不要催供应商"
                  @keyup.enter="submit" />
        <el-button type="primary" size="large" :loading="loading" @click="submit">
          发送
        </el-button>
      </div>
      <p class="composer-hint">Enter 发送 · 助手不会执行写操作</p>
    </footer>
  </div>
</template>

<script setup>
import { computed, nextTick, onMounted, onUnmounted, reactive, ref } from 'vue';
import { assistantChat, assistantChatStream } from '../api';
import MarkdownView from '../components/MarkdownView.vue';

const props = defineProps({
  session: { type: Object, required: true },
  compact: { type: Boolean, default: false }
});

const suggestions = [
  '最近的采购单有哪些逾期风险？',
  '哪些物料库存偏低，需要补货？',
  '供应商交付及时率怎么考核？'
];

const messages = ref([]);
const question = ref('');
const loading = ref(false);
const error = ref('');
const scrollBox = ref(null);
const threadBox = ref(null);
// 是否贴在底部：用户往上翻时停止自动跟随，回到接近底部后恢复
const stickToBottom = ref(true);
let resizeObserver = null;

const hasStreamingMessage = computed(() =>
  messages.value.some((message) => message.streaming));

function buildHistory() {
  return messages.value.slice(-12).map((message) => ({
    role: message.role,
    content: message.content
  }));
}

async function askSuggestion(text) {
  question.value = text;
  await submit();
}

async function submit() {
  const text = question.value.trim();
  if (!text || loading.value) return;

  error.value = '';
  const history = buildHistory();
  messages.value.push({ role: 'user', content: text });
  question.value = '';
  loading.value = true;
  await scrollToBottom(true);

  const reply = reactive({
    role: 'assistant',
    content: '',
    citations: [],
    toolCalls: [],
    streaming: true,
    status: '正在连接模型…'
  });
  messages.value.push(reply);
  await scrollToBottom();

  let buffer = '';
  let flushTimer = null;
  const flush = () => {
    if (flushTimer) {
      clearTimeout(flushTimer);
      flushTimer = null;
    }
    if (buffer) {
      reply.content += buffer;
      buffer = '';
    }
  };
  const enqueue = (chunk) => {
    buffer += chunk;
    if (flushTimer) return;
    flushTimer = setTimeout(() => {
      flushTimer = null;
      flush();
      scrollToBottom();
    }, 40);
  };

  try {
    const done = await assistantChatStream(props.session.token, text, history, {
      onToken: enqueue,
      onTool: (tool) => {
        reply.status = tool.status === 'start'
          ? `正在调用 ${tool.name || '工具'}…`
          : '正在整理结论…';
      }
    });
    flush();
    if (!done && !reply.content.trim()) {
      throw new Error('流式响应中断');
    }
    if (done) {
      reply.citations = done.citations || [];
      reply.toolCalls = done.tool_calls || [];
      if (!reply.content.trim() && done.answer) {
        reply.content = done.answer;
      }
      if (done.status === 'error' && !reply.content.trim()) {
        error.value = done.error || '助手执行失败';
      }
    }
    reply.streaming = false;
    reply.status = '';
    if (!reply.content.trim()) {
      reply.content = error.value ? `（${error.value}）` : '（没有生成回答）';
    }
  } catch (e) {
    flush();
    reply.streaming = false;
    reply.status = '';
    if (!reply.content.trim()) {
      // 流式通道不可用时回退到原的一次性接口，保证可用性。
      try {
        const data = await assistantChat(props.session.token, text, history);
        reply.content = data.answer || '（没有生成回答）';
        reply.citations = data.citations || [];
        reply.toolCalls = data.tool_calls || [];
      } catch (fallbackError) {
        error.value = fallbackError.message;
        messages.value = messages.value.filter((message) => message !== reply);
      }
    } else {
      error.value = e.message;
    }
  } finally {
    loading.value = false;
    await scrollToBottom();
  }
}

function formatArgs(args) {
  return JSON.stringify(args || {}, null, 2);
}

// 视口底部留一点余量，避免像素舍入导致无法判定「已在底部」
function onBodyScroll() {
  const box = scrollBox.value;
  if (!box) return;
  stickToBottom.value =
    box.scrollHeight - box.scrollTop - box.clientHeight < 48;
}

function pinToBottom() {
  const box = scrollBox.value;
  if (!box || !stickToBottom.value) return;
  box.scrollTop = box.scrollHeight;
}

// force=true 用于用户主动发送消息；流式过程中只在用户停在底部时跟随
async function scrollToBottom(force = false) {
  await nextTick();
  if (force) stickToBottom.value = true;
  pinToBottom();
  // Markdown 渲染后高度可能再变一次，下一帧补一次
  requestAnimationFrame(pinToBottom);
}

onMounted(() => {
  if (threadBox.value && typeof ResizeObserver !== 'undefined') {
    // 流式内容持续增长时，Height 变化也要保持在底部
    resizeObserver = new ResizeObserver(() => pinToBottom());
    resizeObserver.observe(threadBox.value);
  }
});

onUnmounted(() => {
  if (resizeObserver) resizeObserver.disconnect();
});
</script>

<style scoped>
.assistant {
  display: flex;
  flex-direction: column;
  height: 100%;
  min-height: 0;
}

.assistant-body {
  flex: 1;
  min-height: 0;
  width: 100%;
  max-width: 1180px;
  margin: 0 auto;
  padding: 28px 30px 20px;
  /* 对话内容一律换行，聊天区不允许出现横向滚动 */
  overflow-x: hidden;
  overflow-y: auto;
  display: flex;
  flex-direction: column;
}

.assistant-body > * {
  flex-shrink: 0;
}

.assistant-body > * + * {
  margin-top: 18px;
}

/* 对话内容始终贴在底部，内容不足一屏时下方不留大片空白。
   用块级布局而不是 flex：flex 列布局会把消息压缩成等高，
   内容超出盒子后会溢出、盖住下一条消息。 */
.assistant-body > .thread {
  display: block;
  margin-top: auto;
}

.assistant-body > .thread > .msg + .msg {
  margin-top: 18px;
}

.intro {
  position: relative;
  padding: 28px 30px 24px;
  border: 1px solid var(--line);
  border-radius: var(--radius-lg);
  background: var(--surface);
  box-shadow: var(--shadow-sm);
  overflow: hidden;
}

.intro::after {
  content: "";
  position: absolute;
  top: 0;
  left: 30px;
  right: 30px;
  height: 2px;
  background: var(--accent);
}

.intro-top {
  position: relative;
  z-index: 1;
  display: flex;
  justify-content: space-between;
  align-items: center;
}

.intro-badge {
  padding: 4px 8px;
  border: 1px solid var(--line);
  border-radius: 5px;
  color: var(--muted);
  font-family: var(--font-mono);
  font-size: 8.5px;
  letter-spacing: 0.12em;
}

.intro h2 {
  position: relative;
  z-index: 1;
  margin: 12px 0 0;
  font-size: clamp(26px, 3vw, 34px);
  line-height: 1.16;
}

.intro-lead {
  position: relative;
  z-index: 1;
  max-width: 620px;
  margin: 14px 0 0;
  color: var(--muted);
  font-size: 13px;
  line-height: 1.85;
}

.intro .chip-row {
  position: relative;
  z-index: 1;
  margin-top: 22px;
}

.intro-rules {
  position: relative;
  z-index: 1;
  display: flex;
  flex-wrap: wrap;
  gap: 18px;
  margin-top: 22px;
  padding-top: 14px;
  border-top: 1px dashed var(--line);
  color: var(--faint);
  font-family: var(--font-mono);
  font-size: 9.5px;
  letter-spacing: 0.1em;
  text-transform: uppercase;
}

.msg {
  display: flex;
  align-items: flex-start;
  gap: 12px;
  width: 100%;
  max-width: 940px;
  margin-left: auto;
  margin-right: auto;
  /* 高度由内容决定，避免被外层拉伸后内容溢出 */
  height: auto;
}

.msg.user {
  flex-direction: row-reverse;
}

.msg-avatar {
  width: 30px;
  height: 30px;
  flex: 0 0 30px;
  display: grid;
  place-items: center;
  margin-top: 18px;
  border-radius: 6px;
  background: var(--ink-800);
  color: #e2e8f0;
  font-family: var(--font-body);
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
  border-radius: 4px 12px 12px 12px;
  background: var(--surface);
  box-shadow: var(--shadow-sm);
  font-size: 13.5px;
  line-height: 1.75;
}

.msg.user .bubble {
  border-color: rgba(30, 64, 175, 0.22);
  border-radius: 12px 4px 12px 12px;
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

.tool-status {
  margin: 8px 0 0;
  color: var(--muted);
  font-size: 11.5px;
}

.thinking span {
  width: 5px;
  height: 5px;
  border-radius: 50%;
  background: var(--accent);
  animation: soft-pulse 1.2s ease-in-out infinite;
}

.thinking span:nth-child(2) {
  animation-delay: 0.15s;
}

.thinking span:nth-child(3) {
  animation-delay: 0.3s;
  margin-right: 6px;
}

.cites {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 6px;
  margin-top: 12px;
  padding-top: 10px;
  border-top: 1px dashed var(--line);
}

.cites-label {
  color: var(--faint);
  font-family: var(--font-mono);
  font-size: 9px;
  letter-spacing: 0.1em;
}

.trace {
  margin-top: 10px;
}

.trace :deep(.el-collapse-item__content) {
  min-width: 0;
}

/* 工具调用改用纵向列表：聊天栏可能只有 400px，表格的固定列宽会撑出横向滚动 */
.trace-list {
  display: flex;
  flex-direction: column;
  gap: 10px;
  min-width: 0;
}

.trace-item {
  min-width: 0;
  padding: 9px 12px;
  border: 1px solid var(--line);
  border-radius: 8px;
  background: rgba(255, 255, 255, 0.55);
}

.trace-head {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 8px;
}

.trace-seq {
  color: var(--faint);
  font-family: var(--font-mono);
  font-size: 10px;
}

.trace-tool {
  flex: 1 1 120px;
  min-width: 0;
  color: var(--text);
  font-family: var(--font-mono);
  font-size: 12px;
  overflow-wrap: anywhere;
}

.trace-time {
  margin-left: auto;
  color: var(--muted);
  font-family: var(--font-mono);
  font-size: 10px;
}

.args {
  margin: 8px 0 0;
  color: var(--text-soft);
  font-family: var(--font-mono);
  font-size: 11px;
  white-space: pre-wrap;
  overflow-wrap: anywhere;
}

.composer {
  position: relative;
  padding: 12px 30px 10px;
  border-top: 1px solid var(--line);
  background: var(--surface);
}

.composer-inner {
  display: flex;
  gap: 10px;
  width: 100%;
  max-width: 1120px;
  margin: 0 auto;
}

.composer-inner :deep(.el-input) {
  flex: 1;
}

.composer-inner :deep(.el-input__wrapper) {
  min-height: 44px;
  background: var(--surface-raised);
}

.composer-inner .el-button {
  min-width: 96px;
  height: 44px;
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
  .assistant-body {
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
}

@media (max-width: 620px) {
  .composer-inner {
    flex-direction: column;
  }

  .composer-inner .el-button {
    width: 100%;
  }
}

/* 停靠栏内的紧凑模式 */
.assistant.compact .intro {
  padding: 18px 14px;
}

.assistant.compact .intro h2 {
  font-size: 20px;
}

.assistant.compact .assistant-body {
  padding: 14px 12px 28px;
}

.assistant.compact .msg {
  gap: 8px;
}
</style>
