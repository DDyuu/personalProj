CREATE EXTENSION IF NOT EXISTS pgcrypto;

CREATE TABLE erp.sys_dept (
  dept_id     bigserial PRIMARY KEY,
  parent_id   bigint       NOT NULL DEFAULT 0,
  ancestors   varchar(255) NOT NULL DEFAULT '',
  dept_name   varchar(64)  NOT NULL,
  order_num   int          NOT NULL DEFAULT 0,
  status      char(1)      NOT NULL DEFAULT '0',
  del_flag    char(1)      NOT NULL DEFAULT '0',
  create_time timestamptz  NOT NULL DEFAULT now()
);

CREATE TABLE erp.sys_user (
  user_id     bigserial PRIMARY KEY,
  dept_id     bigint,
  user_name   varchar(30)  NOT NULL UNIQUE,
  nick_name   varchar(30)  NOT NULL,
  password    varchar(100) NOT NULL,
  status      char(1)      NOT NULL DEFAULT '0',
  del_flag    char(1)      NOT NULL DEFAULT '0',
  create_time timestamptz  NOT NULL DEFAULT now()
);

CREATE TABLE erp.sys_role (
  role_id     bigserial PRIMARY KEY,
  role_name   varchar(30)  NOT NULL,
  role_key    varchar(100) NOT NULL UNIQUE,
  data_scope  char(1)      NOT NULL DEFAULT '3',
  status      char(1)      NOT NULL DEFAULT '0',
  del_flag    char(1)      NOT NULL DEFAULT '0',
  create_time timestamptz  NOT NULL DEFAULT now()
);

CREATE TABLE erp.sys_user_role (
  user_id bigint NOT NULL,
  role_id bigint NOT NULL,
  PRIMARY KEY (user_id, role_id)
);

CREATE TABLE erp.sys_role_dept (
  role_id bigint NOT NULL,
  dept_id bigint NOT NULL,
  PRIMARY KEY (role_id, dept_id)
);

INSERT INTO erp.sys_dept (dept_id, parent_id, ancestors, dept_name, order_num) VALUES
  (1, 0, '0',   '集团总部', 1),
  (2, 1, '0,1', '采购部',   2);

INSERT INTO erp.sys_user (dept_id, user_name, nick_name, password) VALUES
  (1, 'admin', '管理员', crypt('admin123', gen_salt('bf'))),
  (2, 'buyer', '采购员', crypt('buyer123', gen_salt('bf')));

INSERT INTO erp.sys_role (role_name, role_key, data_scope) VALUES
  ('超级管理员', 'admin', '1'),
  ('采购专员',   'buyer', '2');

INSERT INTO erp.sys_user_role (user_id, role_id)
SELECT u.user_id, r.role_id FROM erp.sys_user u, erp.sys_role r
WHERE (u.user_name = 'admin' AND r.role_key = 'admin')
   OR (u.user_name = 'buyer' AND r.role_key = 'buyer');

INSERT INTO erp.sys_role_dept (role_id, dept_id)
SELECT r.role_id, d.dept_id FROM erp.sys_role r, erp.sys_dept d
WHERE r.role_key = 'buyer' AND d.dept_id IN (1, 2);
