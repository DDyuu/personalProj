<template>
  <div class="chat">
    <header class="bar">
      <span class="who">
        {{ session.nickName }} ·
        {{ session.dataScope === 'all' ? '全部数据权限' : '部门 ' + (session.deptIds || []).join(',') }}
      </span>
      <el-button size="small" @click="$emit('logout')">退出</el-button>
    </header>

    <main class="body">
      <div class="ask">
        <el-input v-model="question" placeholder="例如：上个月库存周转率最差的五个物料"
                  @keyup.enter="submit" />
        <el-button type="primary" :loading="loading" @click="submit">提问</el-button>
      </div>

      <p v-if="error" class="error">{{ error }}</p>

      <div v-if="result" class="result">
        <p v-for="note in result.notes" :key="note" class="note">口径：{{ note }}</p>

        <el-collapse v-if="result.sql">
          <el-collapse-item title="查看生成的 SQL" name="sql">
            <pre class="sql">{{ result.sql }}</pre>
          </el-collapse-item>
        </el-collapse>

        <el-alert v-if="result.error" type="error" :title="result.error" :closable="false" />

        <el-table v-if="result.rows && result.rows.length" :data="result.rows" border stripe max-height="420">
          <el-table-column v-for="col in result.columns" :key="col" :prop="col" :label="col" />
        </el-table>
        <p v-else-if="!result.error" class="empty">没有查到数据</p>
      </div>
    </main>
  </div>
</template>

<script setup>
import { ref } from 'vue';
import { ask } from '../api';

const props = defineProps({ session: { type: Object, required: true } });
defineEmits(['logout']);

const question = ref('');
const loading = ref(false);
const error = ref('');
const result = ref(null);

async function submit() {
  if (!question.value.trim()) return;
  loading.value = true;
  error.value = '';
  result.value = null;
  try {
    result.value = await ask(props.session.token, question.value);
  } catch (e) {
    error.value = e.message;
  } finally {
    loading.value = false;
  }
}
</script>

<style scoped>
.chat { display: flex; flex-direction: column; height: 100vh; }
.bar { display: flex; justify-content: space-between; align-items: center; padding: 12px 20px; border-bottom: 1px solid #eee; }
.who { font-size: 13px; color: #333; }
.body { padding: 20px; display: flex; flex-direction: column; gap: 16px; overflow: auto; }
.ask { display: flex; gap: 12px; }
.result { display: flex; flex-direction: column; gap: 12px; }
.note { color: #555; font-size: 12px; margin: 0; }
.sql { background: #f7f7f8; padding: 12px; border-radius: 8px; white-space: pre-wrap; word-break: break-all; }
.empty { color: #888; font-size: 13px; }
.error { color: #e8463a; font-size: 13px; margin: 0; }
</style>
