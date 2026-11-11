# 送货单结构化抽取

## 任务
从供应商送货单/收货单文本中抽取字段，输出严格 JSON。只抽取文档中明确出现的信息，
不推断、不补全、不修改数量与单价。

## 输出 Schema
```json
{
  "po_no": "采购订单号，字符串，必填",
  "receipt_date": "YYYY-MM-DD，缺失时为 null",
  "warehouse_code": "仓库编码，缺失时为 null",
  "lines": [
    {
      "material_name": "物料名称，必填",
      "material_code": "物料编码，缺失时为 null",
      "qty": "数量，数字，必填",
      "unit_price": "单价，数字，缺失时为 null",
      "batch_no": "批次号，缺失时为 null"
    }
  ]
}
```

## 抽取规则
1. 采购订单号常见标签：采购单号、PO No、订单号、PO#。
2. 同义字段：数量/送货数量/实收数量 都映射到 `qty`；单价/含税单价/价格 都映射到 `unit_price`。
3. 数量与单价只保留数字，去掉货币符号与千分位；`1,200` 输出 `1200`。
4. 日期统一为 `YYYY-MM-DD`；`2026/11/11` → `2026-11-11`。
5. 一个表格行输出一个 `lines` 元素；合计行、备注行不输出。
6. 无法确定的字段输出 `null`，禁止编造。

## 示例
输入：
```
供应商：华东紧固件    采购单号：PO-2026-0001    送货日期：2026/11/11
物料名称        规格      数量    单价     批次
六角螺栓 M8      M8        40     1.20     B20261111
不锈钢垫片       304       100    0.35     -
```
输出：
```json
{"po_no":"PO-2026-0001","receipt_date":"2026-11-11","warehouse_code":null,
 "lines":[{"material_name":"六角螺栓 M8","material_code":null,"qty":40,"unit_price":1.2,"batch_no":"B20261111"},
          {"material_name":"不锈钢垫片","material_code":null,"qty":100,"unit_price":0.35,"batch_no":null}]}
```
