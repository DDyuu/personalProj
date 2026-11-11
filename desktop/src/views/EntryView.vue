<template>
  <div class="entry">
    <section class="panel">
      <h3>1. 导入送货单</h3>
      <div class="source">
        <el-upload ref="uploadRef" drag action="#" :auto-upload="false"
                   :show-file-list="false" :on-change="onFileChange"
                   accept=".txt,.md,.csv,.pdf,.png,.jpg,.jpeg">
          <div class="hint">拖入或点击选择文件</div>
          <div class="hint small">文本 / 文本层 PDF / 图片（图片需服务端安装 OCR 依赖）</div>
        </el-upload>
        <div class="paste">
          <el-input v-model="pasted" type="textarea" :rows="8"
                    placeholder="或直接粘贴送货单文本" />
          <el-button type="primary" :loading="extracting" @click="extractPasted">
            抽取粘贴文本
          </el-button>
        </div>
      </div>
      <p v-if="error" class="error">{{ error }}</p>
    </section>

    <section class="panel">
      <div class="row">
        <h3>2. 待确认动作</h3>
        <el-button size="small" @click="loadActions">刷新</el-button>
      </div>
      <el-table :data="actions" size="small" border @row-click="openAction">
        <el-table-column prop="id" label="ID" width="80" />
        <el-table-column prop="actionType" label="类型" width="180" />
        <el-table-column prop="status" label="状态" width="100" />
        <el-table-column label="单号" width="140">
          <template #default="{ row }">{{ poOf(row) }}</template>
        </el-table-column>
        <el-table-column prop="createdAt" label="创建时间" />
      </el-table>
      <p v-if="!actions.length" class="empty">没有待确认动作</p>
    </section>

    <section v-if="draft" class="panel">
      <h3>3. 核对并确认</h3>
      <el-descriptions :column="4" border size="small">
        <el-descriptions-item label="采购单">{{ draft.poNo }}</el-descriptions-item>
        <el-descriptions-item label="供应商">{{ draft.supplierName }}</el-descriptions-item>
        <el-descriptions-item label="收货日期">{{ draft.receiptDate }}</el-descriptions-item>
        <el-descriptions-item label="仓库">
          {{ draft.warehouseCode || draft.warehouseName || '未识别' }}
        </el-descriptions-item>
      </el-descriptions>

      <el-alert v-if="draft.blockers" type="error" :closable="false"
                :title="`存在 ${draft.blockers} 个阻断项，修正后才能确认`" />
      <el-alert v-for="issue in draft.headerIssues || []" :key="issue.code"
                :type="issue.severity === 'block' ? 'error' : 'warning'"
                :title="issue.message" :closable="false" />

      <el-table :data="draft.lines" size="small" border max-height="360">
        <el-table-column prop="lineNo" label="#" width="50" />
        <el-table-column prop="materialCode" label="物料编码" width="110" />
        <el-table-column prop="materialName" label="物料名称" min-width="160" />
        <el-table-column label="数量" width="130">
          <template #default="{ row }">
            <el-input-number v-model="row.qty" :min="0" :precision="3"
                             size="small" controls-position="right" />
          </template>
        </el-table-column>
        <el-table-column label="单价" width="130">
          <template #default="{ row }">
            <el-input-number v-model="row.unitPrice" :min="0" :precision="4"
                             size="small" controls-position="right" />
          </template>
        </el-table-column>
        <el-table-column label="批次号" width="170">
          <template #default="{ row }">
            <el-input v-model="row.batchNo" size="small" />
          </template>
        </el-table-column>
        <el-table-column prop="remainingQty" label="剩余可收" width="100" />
        <el-table-column label="级别" width="80">
          <template #default="{ row }">
            <el-tag :type="tagType(row.level)" size="small">{{ row.level }}</el-tag>
          </template>
        </el-table-column>
        <el-table-column label="说明" min-width="200">
          <template #default="{ row }">{{ issuesText(row) }}</template>
        </el-table-column>
      </el-table>

      <div class="actions">
        <el-button type="primary" :loading="approving"
                   :disabled="!actionId || draft.blockers > 0" @click="approve">
          确认生成入库单
        </el-button>
        <el-button :disabled="!actionId" @click="reject">驳回</el-button>
      </div>

      <el-alert v-if="grn" type="success" :closable="false"
                :title="`已生成 ${grn.grnNo}（草稿），过账后才会写入库存`" />
      <el-button v-if="grn && !grn.posted" type="success" :loading="posting" @click="post">
        过账入库
      </el-button>
    </section>
  </div>
</template>

<script setup>
import { onMounted, ref } from 'vue';
import { ElMessage, ElMessageBox } from 'element-plus';
import {
  approveEntryAction, extractDocument, getEntryAction, listEntryActions,
  postGrn, rejectEntryAction
} from '../api';

const props = defineProps({ session: { type: Object, required: true } });

const uploadRef = ref(null);
const pasted = ref('');
const extracting = ref(false);
const approving = ref(false);
const posting = ref(false);
const error = ref('');
const actions = ref([]);
const actionId = ref(null);
const draft = ref(null);
const grn = ref(null);

onMounted(loadActions);

function tagType(level) {
  if (level === 'block') return 'danger';
  if (level === 'warn') return 'warning';
  if (level === 'info') return 'info';
  return 'success';
}

function issuesText(row) {
  return (row.issues || []).map((i) => i.message).join('；') || '—';
}

function payloadOf(row) {
  return typeof row.payload === 'string' ? JSON.parse(row.payload) : (row.payload || {});
}

function poOf(row) {
  try {
    const payload = payloadOf(row);
    return (payload.draft || payload).poNo || '—';
  } catch {
    return '—';
  }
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
    await runExtract({ fileName: file.name, contentType: guessType(file.name), contentBase64 });
  } catch (e) {
    error.value = e.message;
  } finally {
    uploadRef.value?.clearFiles();
  }
}

async function extractPasted() {
  const text = pasted.value.trim();
  if (!text) {
    error.value = '请先粘贴送货单文本';
    return;
  }
  await runExtract({
    fileName: 'pasted.txt',
    contentType: 'text/plain',
    contentBase64: toBase64Utf8(text)
  });
}

async function runExtract(payload) {
  extracting.value = true;
  error.value = '';
  draft.value = null;
  grn.value = null;
  actionId.value = null;
  try {
    const result = await extractDocument(props.session.token, payload);
    actionId.value = result.actionId;
    draft.value = result.draft;
    await loadActions();
  } catch (e) {
    error.value = e.message;
  } finally {
    extracting.value = false;
  }
}

async function loadActions() {
  try {
    actions.value = await listEntryActions(props.session.token);
  } catch (e) {
    error.value = e.message;
  }
}

async function openAction(row) {
  error.value = '';
  grn.value = null;
  try {
    const detail = await getEntryAction(props.session.token, row.id);
    const payload = payloadOf(detail);
    actionId.value = row.id;
    draft.value = payload.draft || payload;
    grn.value = payload.result || null;
  } catch (e) {
    error.value = e.message;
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
    ElMessage.success(`已生成入库单 ${result.grnNo}`);
    await loadActions();
  } catch (e) {
    error.value = e.message;
  } finally {
    approving.value = false;
  }
}

async function reject() {
  try {
    const { value } = await ElMessageBox.prompt('驳回理由', '驳回待确认动作', {
      inputPlaceholder: '例如：数量与实物不符',
      inputValidator: (v) => (v && v.trim() ? true : '请填写理由')
    });
    await rejectEntryAction(props.session.token, actionId.value, value.trim());
    ElMessage.success('已驳回');
    draft.value = null;
    actionId.value = null;
    grn.value = null;
    await loadActions();
  } catch (e) {
    if (e !== 'cancel' && e !== 'close') error.value = e.message;
  }
}

async function post() {
  posting.value = true;
  error.value = '';
  try {
    await postGrn(props.session.token, grn.value.grnId);
    grn.value = { ...grn.value, posted: true };
    ElMessage.success('过账完成');
    await loadActions();
  } catch (e) {
    error.value = e.message;
  } finally {
    posting.value = false;
  }
}
</script>

<style scoped>
.entry { height: 100%; overflow: auto; padding: 20px; display: flex; flex-direction: column; gap: 16px; }
.panel { border: 1px solid #eee; border-radius: 8px; padding: 16px; display: flex; flex-direction: column; gap: 12px; }
.panel h3 { margin: 0; font-size: 15px; }
.row { display: flex; justify-content: space-between; align-items: center; }
.source { display: grid; grid-template-columns: 320px 1fr; gap: 16px; }
.paste { display: flex; flex-direction: column; gap: 8px; align-items: flex-start; }
.actions { display: flex; gap: 12px; }
.hint { font-size: 13px; color: #555; }
.hint.small { font-size: 12px; color: #888; }
.empty { color: #888; font-size: 13px; margin: 0; }
.error { color: #e8463a; font-size: 13px; margin: 0; }
</style>
