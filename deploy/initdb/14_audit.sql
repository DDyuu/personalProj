CREATE TABLE erp.agent_run (
  run_id        uuid PRIMARY KEY,
  user_id       bigint,
  mode          varchar(16) NOT NULL,
  intent        varchar(64),
  model         varchar(64),
  input_tokens  integer,
  output_tokens integer,
  status        varchar(16) NOT NULL DEFAULT 'running',
  started_at    timestamptz NOT NULL DEFAULT now(),
  ended_at      timestamptz,
  CONSTRAINT ck_run_mode CHECK (mode IN ('interactive','scheduled','mcp')),
  CONSTRAINT ck_run_status CHECK (status IN ('running','success','failed','interrupted'))
);

CREATE TABLE erp.agent_tool_call (
  id          bigserial PRIMARY KEY,
  run_id      uuid NOT NULL REFERENCES erp.agent_run(run_id) ON DELETE CASCADE,
  seq         integer NOT NULL,
  tool_name   varchar(64) NOT NULL,
  args        jsonb,
  result_digest text,
  row_count   integer,
  duration_ms integer,
  risk_level  varchar(8) NOT NULL,
  ok          boolean NOT NULL DEFAULT true,
  error       text,
  created_at  timestamptz NOT NULL DEFAULT now(),
  CONSTRAINT ck_risk_level CHECK (risk_level IN ('READ','DRAFT','WRITE'))
);

CREATE INDEX idx_tool_call_run ON erp.agent_tool_call (run_id, seq);

CREATE TABLE erp.agent_action (
  id          bigserial PRIMARY KEY,
  run_id      uuid NOT NULL REFERENCES erp.agent_run(run_id) ON DELETE CASCADE,
  action_type varchar(64) NOT NULL,
  payload     jsonb NOT NULL,
  status      varchar(16) NOT NULL DEFAULT 'pending',
  approved_by bigint,
  approved_at timestamptz,
  created_at  timestamptz NOT NULL DEFAULT now(),
  CONSTRAINT ck_action_status CHECK (status IN ('pending','approved','rejected'))
);
