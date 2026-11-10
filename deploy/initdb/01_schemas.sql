CREATE SCHEMA IF NOT EXISTS erp;
CREATE SCHEMA IF NOT EXISTS sem;
CREATE SCHEMA IF NOT EXISTS meta;
CREATE SCHEMA IF NOT EXISTS kb;

COMMENT ON SCHEMA erp  IS '业务表，Agent 不可见';
COMMENT ON SCHEMA sem  IS '语义视图，Agent 唯一读取入口';
COMMENT ON SCHEMA meta IS '元数据目录：表、列、指标';
COMMENT ON SCHEMA kb   IS '知识库：制度条款与向量';

DO $$
BEGIN
  IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'erp_agent_ro') THEN
    CREATE ROLE erp_agent_ro LOGIN PASSWORD 'change_me_ro';
  END IF;
END
$$;

GRANT CONNECT ON DATABASE erp TO erp_agent_ro;
GRANT USAGE ON SCHEMA sem TO erp_agent_ro;
GRANT SELECT ON ALL TABLES IN SCHEMA sem TO erp_agent_ro;
ALTER DEFAULT PRIVILEGES IN SCHEMA sem GRANT SELECT ON TABLES TO erp_agent_ro;
ALTER ROLE erp_agent_ro SET search_path = sem;
ALTER ROLE erp_agent_ro SET default_transaction_read_only = on;

DO $$
BEGIN
  IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'erp_meta_ro') THEN
    CREATE ROLE erp_meta_ro LOGIN PASSWORD 'change_me_meta';
  END IF;
END
$$;

GRANT USAGE ON SCHEMA meta TO erp_meta_ro;
GRANT SELECT ON ALL TABLES IN SCHEMA meta TO erp_meta_ro;
ALTER DEFAULT PRIVILEGES IN SCHEMA meta GRANT SELECT ON TABLES TO erp_meta_ro;
ALTER ROLE erp_meta_ro SET search_path = meta;
ALTER ROLE erp_meta_ro SET default_transaction_read_only = on;
