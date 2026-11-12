<template>
  <div class="assistant">
    <main ref="scrollBox" class="body">
      <el-alert v-if="error" type="error" :title="error" :closable="false" />

      <div v-if="!messages.length" class="intro">
        <h3>采购助手</h3>
        <p>
          可以问：某张采购单到哪了、库存够不够、供应商是否超期、制度怎么规定。
          助手只做只读查询，不会替你下草稿或过账。
        </p>
      </div>

      <div v-for="(message, index) in messages" :key="index"
           class="msg" :class="message.role">
        <div class="bubble">
          <div class="text">{{ message.content }}</div>

          <div v-if="message.citations && message.citations.length" class="cites">
            <span class="label">引用</span>
            <el-tag v-for="(cite, ci) in message.citations" :key="ci"
                    size="small" effect="plain">
              {{ cite.ref }}<template v-if="cite.note"> · {{ cite.note }}</template>
            </el-tag>
          </div>

          <el-collapse v-if="message.toolCalls && message.toolCalls.length"
                       class="trace">
            <el-collapse-item :title="`工具调用 ${message.toolCalls.length} 次`"
                              :name="'trace-' + index">
              <el-table :data="message.toolCalls" size="small" border>
                <el-table-column prop="seq" label="#" width="52" />
                <el-table-column prop="tool" label="工具" width="170" />
                <el-table-column label="参数" min-width="220">
                  <template #default="{ row }">
                    <pre class="args">{{ formatArgs(row.args) }}</pre>
                  </template>
                </el-table-column>
                <el-table-column label="结果" width="76">
                  <template #default="{ row }">
                    <el-tag :type="row.ok ? 'success' : 'danger'" size="small">
                      {{ row.ok ? 'ok' : 'fail' }}
                    </el-tag>
                  </template>
                </el-table-column>
                <el-table-column prop="duration_ms" label="耗时(ms)" width="96" />
              </el-table>
            </el-collapse-item>
          </el-collapse>
        </div>
      </div>

      <div v-if="loading" class="msg assistant">
        <div class="bubble thinking">正在查询与核对…</div>
      </div>
    </main>

    <footer class="composer">
      <el-input v-model="question" :disabled="loading"
                placeholder="例如：PO-20241110-001 到哪了？要不要催供应商"
                @keyup.enter="submit" />
      <el-button type="primary" :loading="loading" @click="submit">发送</el-button>
    </footer>
  </div>
</template>

<script setup>
import { nextTick, ref } from 'vue';
import { assistantChat } from '../api';

const props = defineProps({ session: { type: Object, required: true } });

const messages = ref([]);
const question = ref('');
const loading = ref(false);
const error = ref('');
const scrollBox = ref(null);

function buildHistory() {
  return messages.value.slice(-12).map((message) => ({
    role: message.role,
    content: message.content
  }));
}

async function submit() {
  const text = question.value.trim();
  if (!text || loading.value) return;

  error.value = '';
  const history = buildHistory();
  messages.value.push({ role: 'user', content: text });
  question.value = '';
  loading.value = true;
  await scrollToBottom();

  try {
    const data = await assistantChat(props.session.token, text, history);
    messages.value.push({
      role: 'assistant',
      content: data.answer || '（没有生成回答）',
      citations: data.citations || [],
      toolCalls: data.tool_calls || []
    });
  } catch (e) {
    error.value = e.message;
  } finally {
    loading.value = false;
    await scrollToBottom();
  }
}

function formatArgs(args) {
  return JSON.stringify(args || {}, null, 2);
}

async function scrollToBottom() {
  await nextTick();
  if (scrollBox.value) {
    scrollBox.value.scrollTop = scrollBox.value.scrollHeight;
  }
}
</script>

<style scoped>
.assistant { display: flex; flex-direction: column; height: 100%; }
.body { flex: 1; min-height: 0; overflow: auto; padding: 20px; display: flex;
        flex-direction: column; gap: 16px; }
.intro h3 { margin: 0 0 8px; font-size: 16px; }
.intro p { margin: 0; color: #666; font-size: 13px; line-height: 1.7; max-width: 720px; }
.msg { display: flex; }
.msg.user { justify-content: flex-end; }
.msg.assistant { justify-content: flex-start; }
.bubble { max-width: 78%; padding: 12px 14px; border-radius: 10px;
          background: #f5f6f8; font-size: 14px; line-height: 1.7; }
.msg.user .bubble { background: #e8f3ff; }
.text { white-space: pre-wrap; word-break: break-word; }
.thinking { color: #888; }
.cites { display: flex; flex-wrap: wrap; align-items: center; gap: 8px; margin-top: 10px; }
.cites .label { font-size: 12px; color: #777; }
.trace { margin-top: 10px; }
.args { margin: 0; white-space: pre-wrap; word-break: break-all; font-size: 12px; }
.composer { display: flex; gap: 12px; padding: 12px 20px; border-top: 1px solid #eee; }
</style>
