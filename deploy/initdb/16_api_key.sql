-- MCP 专用 API Key。只存 SHA-256 摘要，明文仅出现在本文件的演示数据里。
CREATE TABLE IF NOT EXISTS erp.sys_api_key (
    id           bigserial PRIMARY KEY,
    user_id      bigint      NOT NULL REFERENCES erp.sys_user (user_id),
    name         varchar(64) NOT NULL,
    key_hash     char(64)    NOT NULL UNIQUE,
    status       char(1)     NOT NULL DEFAULT '0',
    created_at   timestamptz NOT NULL DEFAULT now(),
    last_used_at timestamptz
);

COMMENT ON COLUMN erp.sys_api_key.status IS '0 正常，1 吊销';

INSERT INTO erp.sys_api_key (user_id, name, key_hash)
VALUES
    (1, 'demo-admin', encode(digest('erp_demo_admin_key_0001', 'sha256'), 'hex')),
    (2, 'demo-buyer', encode(digest('erp_demo_buyer_key_0001', 'sha256'), 'hex'))
ON CONFLICT (key_hash) DO NOTHING;
