<template>
  <div class="markdown" v-html="parsed.html" @click="openTablePreview"></div>
  <el-dialog v-model="tablePreviewVisible" fullscreen
             append-to-body :title="tablePreviewTitle">
    <div class="md-table-dialog-body markdown" v-html="tablePreviewHtml"></div>
  </el-dialog>
</template>

<script setup>
import { computed, ref } from 'vue';
import { marked } from 'marked';
import DOMPurify from 'dompurify';

marked.setOptions({ gfm: true, breaks: true });

// 模型输出属于不可信内容：先渲染 Markdown，再做 HTML 白名单清洗。
DOMPurify.addHook('afterSanitizeAttributes', (node) => {
  if (node.tagName === 'A') {
    node.setAttribute('target', '_blank');
    node.setAttribute('rel', 'noopener noreferrer');
  }
});

const props = defineProps({
  content: { type: String, default: '' },
  streaming: { type: Boolean, default: false }
});

// 模型输出常见的两类不规范写法会让页面直接显示 "##" 原文：
// 1) 列表后直接跟标题、标题前缺空行，CommonMark 会当成列表项延续文本；
// 2) 标题挤在句子中间，例如 "列。## 结论：有 18 张已审"，不是合法标题。
// 这里只在代码块之外的正文里补空行 / 断行，不改写文字内容。
const INLINE_HEADING = /([。！？；：，、.!?;:,]|\s)\s*(#{2,6})\s+/g;

function splitInlineHeadings(line) {
  // 行内代码（`...`）里的 ## 保持原样
  return line
    .split(/(`[^`]*`)/)
    .map((part, index) => (index % 2 === 1
      ? part
      : part.replace(INLINE_HEADING, '$1\n\n$2 ')))
    .join('');
}

function normalizeMarkdown(source) {
  const lines = source.split('\n');
  const out = [];
  let fenced = false;

  const pushLine = (line) => {
    const prev = out.length ? out[out.length - 1] : '';
    const heading = /^#{1,6}\s/.test(line);
    const tableRow = /^\s*\|/.test(line);
    const prevIsTable = /^\s*\|/.test(prev);
    if (prev.trim() !== '' && (heading || (tableRow && !prevIsTable))) {
      out.push('');
    }
    out.push(line);
  };

  for (const line of lines) {
    if (/^\s*(```|~~~)/.test(line)) {
      fenced = !fenced;
      out.push(line);
      continue;
    }
    if (fenced) {
      out.push(line);
      continue;
    }
    for (const part of splitInlineHeadings(line).split('\n')) {
      pushLine(part);
    }
  }
  return out.join('\n');
}

// 流式光标必须落在最后一个块级元素内部，否则会跑到下一行开头。
const CURSOR = '<span class="md-cursor"></span>';
const BLOCK_END = /<\/(p|li|h[1-6]|td|th|blockquote|pre)>/g;

function appendCursor(html) {
  let lastIndex = -1;
  let match;
  BLOCK_END.lastIndex = 0;
  while ((match = BLOCK_END.exec(html)) !== null) {
    lastIndex = match.index;
  }
  if (lastIndex < 0) return html + CURSOR;
  return html.slice(0, lastIndex) + CURSOR + html.slice(lastIndex);
}

// 宽表在聊天气泡里放不下（尤其 400px 停靠栏），改成一个入口卡片，
// 点击后在弹层里按内容列宽完整查看；窄表仍内联显示。
const MIN_PREVIEW_COLS = 4;

const tablePreviewVisible = ref(false);
const tablePreviewHtml = ref('');
const tablePreviewTitle = ref('');

function extractWideTables(html) {
  if (typeof DOMParser === 'undefined' || !html.includes('<table')) {
    return { html, tables: [] };
  }
  const doc = new DOMParser().parseFromString(`<div>${html}</div>`, 'text/html');
  const root = doc.body.firstElementChild;
  if (!root) return { html, tables: [] };

  const tables = [];
  for (const table of root.querySelectorAll('table')) {
    const headRow = table.querySelector('thead tr:last-child') || table.querySelector('tr');
    const cols = headRow ? headRow.children.length : 0;
    if (cols < MIN_PREVIEW_COLS) continue;
    const body = table.querySelector('tbody');
    const rows = body ? body.rows.length : Math.max(0, table.rows.length - 1);
    const index = tables.length;
    tables.push({ html: table.outerHTML, cols, rows });

    const card = doc.createElement('button');
    card.type = 'button';
    card.className = 'md-table-card';
    card.dataset.index = String(index);
    card.innerHTML = '<span class="md-table-card-label">表格</span>'
      + `<span class="md-table-card-meta">${cols} 列 × ${rows} 行</span>`
      + '<span class="md-table-card-action">全屏查看</span>';
    table.replaceWith(card);
  }
  return { html: tables.length ? root.innerHTML : html, tables };
}

const parsed = computed(() => {
  const source = props.content || '';
  if (!source.trim()) return { html: '', tables: [] };
  const html = String(marked.parse(normalizeMarkdown(source), { async: false }));
  const safe = DOMPurify.sanitize(html, {
    USE_PROFILES: { html: true },
    ADD_ATTR: ['target', 'rel']
  });
  const { html: transformed, tables } = extractWideTables(safe);
  return {
    html: props.streaming ? appendCursor(transformed) : transformed,
    tables
  };
});

function openTablePreview(event) {
  const card = event.target.closest?.('.md-table-card');
  if (!card) return;
  const table = parsed.value.tables[Number(card.dataset.index)];
  if (!table) return;
  tablePreviewHtml.value = table.html;
  tablePreviewTitle.value = `表格预览 · ${table.cols} 列 × ${table.rows} 行`;
  tablePreviewVisible.value = true;
}
</script>

<style scoped>
.markdown {
  color: var(--text-soft);
  font-size: 13.5px;
  line-height: 1.8;
  overflow-wrap: anywhere;
}

.markdown :deep(> :first-child) {
  margin-top: 0;
}

.markdown :deep(> :last-child) {
  margin-bottom: 0;
}

.markdown :deep(h1),
.markdown :deep(h2),
.markdown :deep(h3),
.markdown :deep(h4) {
  margin: 18px 0 8px;
  color: var(--text);
  font-family: var(--font-display);
  font-weight: 600;
  line-height: 1.3;
  letter-spacing: -0.01em;
}

.markdown :deep(h1) { font-size: 22px; }
.markdown :deep(h2) { font-size: 19px; }
.markdown :deep(h3) { font-size: 16.5px; }
.markdown :deep(h4) { font-size: 14.5px; }

.markdown :deep(p) {
  margin: 0 0 10px;
}

.markdown :deep(ul),
.markdown :deep(ol) {
  margin: 0 0 10px;
  padding-left: 1.45em;
}

.markdown :deep(li) {
  margin: 4px 0;
}

.markdown :deep(li > p) {
  margin: 0;
}

.markdown :deep(strong) {
  color: var(--text);
  font-weight: 600;
}

.markdown :deep(em) {
  color: var(--text-soft);
}

.markdown :deep(a) {
  color: var(--accent-deep);
  text-decoration: underline;
  text-decoration-color: rgba(30, 64, 175, 0.35);
  text-underline-offset: 3px;
}

.markdown :deep(a:hover) {
  text-decoration-color: var(--accent);
}

.markdown :deep(code) {
  padding: 1px 5px;
  border-radius: 4px;
  background: rgba(15, 23, 42, 0.06);
  color: var(--accent-deep);
  font-family: var(--font-mono);
  font-size: 11.5px;
}

.markdown :deep(pre) {
  margin: 10px 0;
  padding: 12px 14px;
  border-radius: 8px;
  background: var(--ink-900);
  color: #e2e8f0;
  font-size: 11.5px;
  line-height: 1.65;
  overflow-x: auto;
}

.markdown :deep(pre code) {
  padding: 0;
  border-radius: 0;
  background: transparent;
  color: inherit;
  font-size: inherit;
}

.markdown :deep(blockquote) {
  margin: 10px 0;
  padding: 4px 14px;
  border-left: 3px solid var(--accent);
  border-radius: 0 6px 6px 0;
  background: rgba(30, 64, 175, 0.055);
  color: var(--muted);
}

.markdown :deep(blockquote p) {
  margin: 0;
}

.markdown :deep(table) {
  width: 100%;
  max-width: 100%;
  margin: 10px 0;
  border-collapse: collapse;
  table-layout: fixed;
  font-size: 12px;
}

.markdown :deep(th),
.markdown :deep(td) {
  padding: 7px 9px;
  border: 1px solid var(--line);
  text-align: left;
  vertical-align: top;
  white-space: normal;
  overflow-wrap: anywhere;
}

.markdown :deep(th) {
  background: rgba(15, 23, 42, 0.04);
  color: var(--muted);
  font-size: 10.5px;
  font-weight: 600;
  letter-spacing: 0.06em;
  text-transform: uppercase;
}

.markdown :deep(tr:nth-child(even) td) {
  background: rgba(248, 250, 252, 0.7);
}

/* 宽表：气泡内只显示入口卡片，点击打开全屏弹层（v-html 内容需要 :deep） */
.markdown :deep(.md-table-card) {
  display: flex;
  align-items: center;
  gap: 8px;
  width: 100%;
  margin: 10px 0;
  padding: 9px 12px;
  border: 1px solid var(--line);
  border-radius: 8px;
  background: rgba(15, 23, 42, 0.03);
  color: var(--text-soft);
  font-family: var(--font-body);
  font-size: 12px;
  line-height: 1.6;
  text-align: left;
  cursor: pointer;
  transition: border-color 160ms ease, background-color 160ms ease;
}

.markdown :deep(.md-table-card:hover) {
  border-color: rgba(30, 64, 175, 0.35);
  background: rgba(30, 64, 175, 0.05);
}

.markdown :deep(.md-table-card-label) {
  color: var(--text);
  font-weight: 600;
}

.markdown :deep(.md-table-card-meta) {
  color: var(--muted);
  font-family: var(--font-mono);
  font-size: 10.5px;
}

.markdown :deep(.md-table-card-action) {
  margin-left: auto;
  color: var(--accent-deep);
  font-size: 11.5px;
}

.md-table-dialog-body {
  max-height: calc(100vh - 200px);
  overflow: auto;
}

/* 弹层里列宽按内容自适应，必要时横向滚动；气泡内仍保持整宽换行 */
.md-table-dialog-body :deep(table) {
  width: auto;
  min-width: 100%;
  max-width: none;
  table-layout: auto;
}

.md-table-dialog-body :deep(thead th) {
  position: sticky;
  top: 0;
  z-index: 1;
  background: #f8fafc;
}

.markdown :deep(hr) {
  margin: 16px 0;
  border: none;
  border-top: 1px dashed var(--line-strong);
}

.markdown :deep(img) {
  max-width: 100%;
  border-radius: 8px;
}

.markdown :deep(.md-cursor) {
  display: inline-block;
  width: 2px;
  height: 1em;
  margin-left: 3px;
  border-radius: 1px;
  background: var(--accent);
  vertical-align: -0.15em;
  animation: md-cursor-blink 0.9s steps(1) infinite;
}

@keyframes md-cursor-blink {
  0%, 50% { opacity: 1; }
  50.01%, 100% { opacity: 0; }
}
</style>
