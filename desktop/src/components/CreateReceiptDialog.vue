<template>
  <el-dialog :model-value="modelValue" title="生成收货单草稿" width="760px" append-to-body
             @update:model-value="emit('update:modelValue', $event)">
    <div class="form-grid">
      <el-date-picker v-model="form.receiptDate" type="date" value-format="YYYY-MM-DD"
                      placeholder="收货日期" style="width: 100%" />
      <el-select v-model="form.warehouseId" placeholder="收货仓库" style="width: 100%">
        <el-option v-for="item in warehouses" :key="item.id"
                   :label="`${item.code} · ${item.name}`" :value="item.id" />
      </el-select>
    </div>

    <el-table :data="form.lines" size="small" border>
      <el-table-column prop="materialName" label="物料" min-width="160" />
      <el-table-column label="可收数量" width="110" align="right">
        <template #default="{ row }">{{ num(row.openQty) }}</template>
      </el-table-column>
      <el-table-column label="本次收货" width="150">
        <template #default="{ row }">
          <el-input-number v-model="row.qty" :min="0" :max="row.openQty" :step="1"
                           controls-position="right" style="width: 100%" />
        </template>
      </el-table-column>
      <el-table-column label="批次号" width="180">
        <template #default="{ row }">
          <el-input v-model="row.batchNo" placeholder="留空自动生成" />
        </template>
      </el-table-column>
    </el-table>

    <p v-if="error" class="error-text">{{ error }}</p>

    <template #footer>
      <el-button @click="emit('update:modelValue', false)">取消</el-button>
      <el-button type="primary" :loading="submitting" @click="submit">生成草稿</el-button>
    </template>
  </el-dialog>
</template>

<script setup>
import { reactive, ref, watch } from 'vue';
import { ElMessage } from 'element-plus';
import { createReceiptFromPo, listMasterWarehouses } from '../api';

const props = defineProps({
  modelValue: { type: Boolean, default: false },
  session: { type: Object, required: true },
  poDetail: { type: Object, default: null }
});
const emit = defineEmits(['update:modelValue', 'created']);

const warehouses = ref([]);
const submitting = ref(false);
const error = ref('');
const form = reactive({
  receiptDate: '',
  warehouseId: null,
  lines: []
});

function num(value) {
  return Number(value || 0).toLocaleString('zh-CN', { maximumFractionDigits: 4 });
}

function reset() {
  error.value = '';
  form.receiptDate = new Date().toISOString().slice(0, 10);
  form.warehouseId = null;
  form.lines = (props.poDetail?.lines || [])
    .filter((line) => Number(line.openQty) > 0)
    .map((line) => ({
      poLineId: line.id,
      materialName: line.materialName,
      openQty: Number(line.openQty),
      qty: Number(line.openQty),
      batchNo: ''
    }));
}

async function loadWarehouses() {
  try {
    const data = await listMasterWarehouses(props.session.token);
    warehouses.value = data.items || [];
  } catch (e) {
    error.value = e.message;
  }
}

async function submit() {
  const poId = props.poDetail?.head?.id;
  if (!poId) {
    error.value = '采购单详情未加载，无法生成收货单';
    return;
  }
  submitting.value = true;
  error.value = '';
  try {
    await createReceiptFromPo(props.session.token, poId, {
      receiptDate: form.receiptDate,
      warehouseId: form.warehouseId,
      lines: form.lines.map((row) => ({
        poLineId: row.poLineId,
        qty: row.qty,
        batchNo: row.batchNo
      }))
    });
    ElMessage.success('收货单草稿已生成');
    emit('update:modelValue', false);
    emit('created');
  } catch (e) {
    error.value = e.message;
  } finally {
    submitting.value = false;
  }
}

watch(() => props.modelValue, (open) => {
  if (open) {
    reset();
    loadWarehouses();
  }
});
</script>

<style scoped>
.form-grid {
  display: grid;
  grid-template-columns: 1fr 1fr;
  gap: 10px;
  margin-bottom: 14px;
}
</style>
