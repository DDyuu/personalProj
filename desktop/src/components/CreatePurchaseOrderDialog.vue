<template>
  <el-dialog :model-value="modelValue" title="新建采购单" width="880px" append-to-body
             @update:model-value="emit('update:modelValue', $event)">
    <div class="form-grid">
      <el-select v-model="form.supplierId" filterable placeholder="供应商" style="width: 100%">
        <el-option v-for="item in suppliers" :key="item.id"
                   :label="`${item.code} · ${item.name}`" :value="item.id" />
      </el-select>
      <el-date-picker v-model="form.orderDate" type="date" value-format="YYYY-MM-DD"
                      placeholder="下单日期" style="width: 100%" />
      <el-date-picker v-model="form.expectedDate" type="date" value-format="YYYY-MM-DD"
                      placeholder="交期（可空）" style="width: 100%" />
    </div>

    <el-table :data="form.lines" size="small" border class="line-table">
      <el-table-column label="#" width="46">
        <template #default="{ $index }">{{ $index + 1 }}</template>
      </el-table-column>
      <el-table-column label="物料" min-width="220">
        <template #default="{ row }">
          <el-select v-model="row.materialId" filterable placeholder="选择物料"
                     style="width: 100%">
            <el-option v-for="item in materials" :key="item.id"
                       :label="`${item.code} · ${item.name}`" :value="item.id" />
          </el-select>
        </template>
      </el-table-column>
      <el-table-column label="数量" width="140">
        <template #default="{ row }">
          <el-input-number v-model="row.qty" :min="0" :step="1" controls-position="right"
                           style="width: 100%" />
        </template>
      </el-table-column>
      <el-table-column label="单价" width="140">
        <template #default="{ row }">
          <el-input-number v-model="row.unitPrice" :min="0" :step="1" controls-position="right"
                           style="width: 100%" />
        </template>
      </el-table-column>
      <el-table-column label="金额" width="120" align="right">
        <template #default="{ row }">{{ money(lineAmount(row)) }}</template>
      </el-table-column>
      <el-table-column width="60">
        <template #default="{ $index }">
          <el-button link type="danger" @click="removeLine($index)">删除</el-button>
        </template>
      </el-table-column>
    </el-table>

    <div class="line-foot">
      <el-button size="small" @click="addLine">添加一行</el-button>
      <span class="muted">合计：{{ money(total) }}</span>
    </div>

    <p v-if="error" class="error-text">{{ error }}</p>

    <template #footer>
      <el-button @click="emit('update:modelValue', false)">取消</el-button>
      <el-button type="primary" :loading="submitting" @click="submit">创建草稿</el-button>
    </template>
  </el-dialog>
</template>

<script setup>
import { computed, reactive, ref, watch } from 'vue';
import { ElMessage } from 'element-plus';
import {
  createPurchaseOrder, listMasterMaterials, listMasterSuppliers
} from '../api';

const props = defineProps({
  modelValue: { type: Boolean, default: false },
  session: { type: Object, required: true }
});
const emit = defineEmits(['update:modelValue', 'created']);

const suppliers = ref([]);
const materials = ref([]);
const submitting = ref(false);
const error = ref('');
const form = reactive({
  supplierId: null,
  orderDate: '',
  expectedDate: '',
  lines: []
});

const total = computed(() => form.lines.reduce((sum, row) => sum + lineAmount(row), 0));

function lineAmount(row) {
  return Number(row.qty || 0) * Number(row.unitPrice || 0);
}

function money(value) {
  return Number(value || 0).toLocaleString('zh-CN', {
    minimumFractionDigits: 2, maximumFractionDigits: 2
  });
}

function reset() {
  form.supplierId = null;
  form.orderDate = '';
  form.expectedDate = '';
  form.lines = [{ materialId: null, qty: 1, unitPrice: 0 }];
  error.value = '';
}

function addLine() {
  form.lines.push({ materialId: null, qty: 1, unitPrice: 0 });
}

function removeLine(index) {
  form.lines.splice(index, 1);
  if (!form.lines.length) addLine();
}

async function loadOptions() {
  try {
    const [supplierData, materialData] = await Promise.all([
      listMasterSuppliers(props.session.token),
      listMasterMaterials(props.session.token)
    ]);
    suppliers.value = supplierData.items || [];
    materials.value = materialData.items || [];
  } catch (e) {
    error.value = e.message;
  }
}

async function submit() {
  submitting.value = true;
  error.value = '';
  try {
    await createPurchaseOrder(props.session.token, {
      supplierId: form.supplierId,
      orderDate: form.orderDate,
      expectedDate: form.expectedDate || null,
      lines: form.lines.map((row) => ({
        materialId: row.materialId,
        qty: row.qty,
        unitPrice: row.unitPrice
      }))
    });
    ElMessage.success('采购单草稿已创建');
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
    loadOptions();
  }
});
</script>

<style scoped>
.form-grid {
  display: grid;
  grid-template-columns: 1.4fr 1fr 1fr;
  gap: 10px;
  margin-bottom: 14px;
}

.line-table :deep(.el-table__cell) {
  padding: 6px 0;
}

.line-foot {
  display: flex;
  align-items: center;
  gap: 12px;
  margin-top: 12px;
}
</style>
