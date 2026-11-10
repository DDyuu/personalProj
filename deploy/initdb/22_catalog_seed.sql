INSERT INTO meta.table_catalog (schema_name, table_name, name_cn, description, grain, domain, row_scope_column) VALUES
('sem','v_purchase_order',       '采购订单',   '采购单头，含供应商与汇总数量', '一行一张采购单', 'purchase', 'dept_id'),
('sem','v_purchase_order_line',  '采购订单行', '采购单行项目，含物料与未收数量', '一行一个行项目', 'purchase', 'dept_id'),
('sem','v_receipt',              '收货单',     '收货单头，含关联采购单与收货金额', '一行一张收货单', 'purchase', 'dept_id'),
('sem','v_inventory_batch',      '批次库存',   '当前在库批次，含库龄与金额', '一行一个批次', 'stock', 'dept_id'),
('sem','v_stock_movement',       '库存流水',   '出入库流水明细', '一行一条流水', 'stock', 'dept_id'),
('sem','v_inventory_turnover',   '库存周转',   '按月物料周转率', '一行一物料一月', 'stock', NULL),
('sem','v_supplier_perf',        '供应商表现', '供应商交付及时率与采购金额', '一行一个供应商', 'purchase', NULL),
('sem','v_material_slow_moving', '呆滞物料',   '超过 90 天无出库且仍有库存的物料', '一行一个物料', 'stock', NULL);

INSERT INTO meta.metric (code, name_cn, sql_expr, grain, definition_note) VALUES
('turnover_ratio', '库存周转率',
 'outbound_cost / avg_inventory_cost', 'month',
 '期间出库成本除以平均库存成本，取自 v_inventory_turnover'),
('on_time_rate', '交付及时率',
 'on_time_count / received_po_count', 'supplier',
 '按首次收货日期不晚于预计到货日计算，未收货的采购单不计入分母，取自 v_supplier_perf'),
('slow_moving_days', '呆滞天数',
 'current_date - last_out_at::date', 'material',
 '距最近一次出库的天数，超过 90 天视为呆滞，取自 v_material_slow_moving');

INSERT INTO meta.column_catalog (table_name, column_name, name_cn, synonyms, data_type, unit, is_sensitive) VALUES
('v_purchase_order','po_no','采购单号', ARRAY['订单号','采购编号','PO号'], 'varchar','',false),
('v_purchase_order','supplier_name','供应商名称', ARRAY['供应商','厂家'], 'varchar','',false),
('v_purchase_order','order_date','下单日期', ARRAY['采购日期','订单日期'], 'date','',false),
('v_purchase_order','expected_date','预计到货日期', ARRAY['交期','预计到货'], 'date','',false),
('v_purchase_order','status','订单状态', ARRAY['状态'], 'varchar','',false),
('v_purchase_order','total_amount','订单总金额', ARRAY['金额','采购金额'], 'numeric','元',true),
('v_inventory_batch','material_code','物料编码', ARRAY['物料号','料号'], 'varchar','',false),
('v_inventory_batch','material_name','物料名称', ARRAY['品名','物料'], 'varchar','',false),
('v_inventory_batch','qty_on_hand','在库数量', ARRAY['库存量','结存数量','库存'], 'numeric','',false),
('v_inventory_batch','age_days','库龄', ARRAY['在库天数','存放天数'], 'integer','天',false),
('v_inventory_batch','amount','库存金额', ARRAY['库存价值','占用资金'], 'numeric','元',true),
('v_inventory_turnover','turnover_ratio','库存周转率', ARRAY['周转率','周转次数'], 'numeric','次',false),
('v_inventory_turnover','stat_month','统计月份', ARRAY['月份','月度'], 'date','',false),
('v_material_slow_moving','days_since_last_out','呆滞天数', ARRAY['未动天数','积压天数'], 'integer','天',false);
