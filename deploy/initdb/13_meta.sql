CREATE TABLE meta.table_catalog (
  id          bigserial PRIMARY KEY,
  schema_name varchar(32) NOT NULL,
  table_name  varchar(64) NOT NULL,
  name_cn     varchar(64) NOT NULL,
  description text,
  grain       varchar(64),
  domain      varchar(32) NOT NULL DEFAULT 'purchase',
  row_hint    integer,
  row_scope_column varchar(64),
  UNIQUE (schema_name, table_name)
);

COMMENT ON COLUMN meta.table_catalog.row_scope_column IS
  '行级权限注入所依据的列名；为 NULL 表示该视图为聚合口径，仅允许拥有全量数据权限的用户查询';

CREATE TABLE meta.column_catalog (
  id           bigserial PRIMARY KEY,
  table_name   varchar(64) NOT NULL,
  column_name  varchar(64) NOT NULL,
  name_cn      varchar(64) NOT NULL,
  synonyms     text[]      NOT NULL DEFAULT '{}',
  data_type    varchar(32),
  unit         varchar(16),
  enum_values  jsonb,
  is_sensitive boolean     NOT NULL DEFAULT false,
  UNIQUE (table_name, column_name)
);

CREATE INDEX idx_column_synonyms ON meta.column_catalog USING gin (synonyms);

CREATE TABLE meta.metric (
  id              bigserial PRIMARY KEY,
  code            varchar(64) NOT NULL UNIQUE,
  name_cn         varchar(64) NOT NULL,
  sql_expr        text        NOT NULL,
  grain           varchar(32),
  definition_note text
);
