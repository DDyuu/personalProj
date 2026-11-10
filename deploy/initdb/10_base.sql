CREATE TABLE erp.md_material (
  id            bigserial PRIMARY KEY,
  code          varchar(32)  NOT NULL UNIQUE,
  name          varchar(128) NOT NULL,
  spec          varchar(128),
  unit          varchar(16)  NOT NULL,
  category      varchar(32),
  safety_stock  numeric(18,4) NOT NULL DEFAULT 0,
  status        varchar(16)  NOT NULL DEFAULT 'ACTIVE',
  created_at    timestamptz  NOT NULL DEFAULT now(),
  updated_at    timestamptz  NOT NULL DEFAULT now()
);

CREATE TABLE erp.md_supplier (
  id            bigserial PRIMARY KEY,
  code          varchar(32)  NOT NULL UNIQUE,
  name          varchar(128) NOT NULL,
  contact       varchar(64),
  payment_terms varchar(32),
  dept_id       bigint,
  status        varchar(16)  NOT NULL DEFAULT 'ACTIVE',
  created_at    timestamptz  NOT NULL DEFAULT now()
);

CREATE TABLE erp.md_customer (
  id         bigserial PRIMARY KEY,
  code       varchar(32)  NOT NULL UNIQUE,
  name       varchar(128) NOT NULL,
  dept_id    bigint,
  status     varchar(16)  NOT NULL DEFAULT 'ACTIVE',
  created_at timestamptz  NOT NULL DEFAULT now()
);

CREATE TABLE erp.md_warehouse (
  id         bigserial PRIMARY KEY,
  code       varchar(32)  NOT NULL UNIQUE,
  name       varchar(128) NOT NULL,
  dept_id    bigint,
  status     varchar(16)  NOT NULL DEFAULT 'ACTIVE',
  created_at timestamptz  NOT NULL DEFAULT now()
);

CREATE INDEX idx_material_name_trgm ON erp.md_material USING gin (name gin_trgm_ops);
