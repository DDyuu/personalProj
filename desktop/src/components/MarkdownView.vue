<template>
  <div class="markdown" v-html="rendered"></div>
</template>

<script setup>
import { computed } from 'vue';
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
  content: { type: String, default: '' }
});

const rendered = computed(() => {
  const source = props.content || '';
  if (!source.trim()) return '';
  const html = String(marked.parse(source, { async: false }));
  return DOMPurify.sanitize(html, {
    USE_PROFILES: { html: true },
    ADD_ATTR: ['target', 'rel']
  });
});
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
  text-decoration-color: rgba(177, 90, 42, 0.35);
  text-underline-offset: 3px;
}

.markdown :deep(a:hover) {
  text-decoration-color: var(--accent);
}

.markdown :deep(code) {
  padding: 1px 5px;
  border-radius: 4px;
  background: rgba(29, 34, 26, 0.065);
  color: var(--accent-deep);
  font-family: var(--font-mono);
  font-size: 11.5px;
}

.markdown :deep(pre) {
  margin: 10px 0;
  padding: 12px 14px;
  border-radius: 9px;
  background: #1d211b;
  color: #e8e2d4;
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
  border-radius: 0 8px 8px 0;
  background: rgba(177, 90, 42, 0.06);
  color: var(--muted);
}

.markdown :deep(blockquote p) {
  margin: 0;
}

.markdown :deep(table) {
  display: block;
  width: 100%;
  max-width: 100%;
  margin: 10px 0;
  border-collapse: collapse;
  overflow-x: auto;
  font-size: 12px;
}

.markdown :deep(th),
.markdown :deep(td) {
  padding: 7px 9px;
  border: 1px solid var(--line);
  text-align: left;
  vertical-align: top;
  white-space: nowrap;
}

.markdown :deep(th) {
  background: rgba(29, 34, 26, 0.045);
  color: var(--muted);
  font-size: 10.5px;
  font-weight: 600;
  letter-spacing: 0.06em;
  text-transform: uppercase;
}

.markdown :deep(tr:nth-child(even) td) {
  background: rgba(255, 253, 248, 0.45);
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
</style>
