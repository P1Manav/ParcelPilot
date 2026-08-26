BEGIN;

DROP VIEW IF EXISTS v_pending_escalations CASCADE;
DROP VIEW IF EXISTS v_dashboard_kpis CASCADE;

DROP TABLE IF EXISTS messages CASCADE;
DROP TABLE IF EXISTS conversations CASCADE;
DROP TABLE IF EXISTS low_trust_sources CASCADE;
DROP TABLE IF EXISTS feedback CASCADE;
DROP TABLE IF EXISTS audit_log CASCADE;
DROP TABLE IF EXISTS actions CASCADE;
DROP TABLE IF EXISTS tickets CASCADE;
DROP TABLE IF EXISTS orders CASCADE;
DROP TABLE IF EXISTS accounts CASCADE;

COMMIT;

CREATE EXTENSION IF NOT EXISTS "uuid-ossp";
CREATE EXTENSION IF NOT EXISTS pgcrypto;  -- for gen_random_uuid()

-- ============================================================
-- Core data (loaded from xlsx)
-- ============================================================

CREATE TABLE accounts (
    account_id      TEXT PRIMARY KEY,
    account_name    TEXT NOT NULL,
    account_tier    TEXT CHECK (account_tier IN ('Enterprise', 'Growth', 'Standard')),
    contact_email   TEXT,
    contract_type   TEXT,
    created_at      TIMESTAMPTZ DEFAULT NOW(),
    metadata        JSONB DEFAULT '{}'::jsonb
);

CREATE TABLE orders (
    order_id         TEXT PRIMARY KEY,
    account_id       TEXT REFERENCES accounts(account_id) ON DELETE SET NULL,
    status           TEXT NOT NULL CHECK (status IN ('DRAFT', 'BOOKED', 'PICKED_UP', 'DELIVERED', 'CANCELLED')),
    carrier          TEXT,
    service_type     TEXT,
    scheduled_pickup TIMESTAMPTZ,
    actual_pickup    TIMESTAMPTZ,
    destination      TEXT,
    origin           TEXT,
    created_at       TIMESTAMPTZ DEFAULT NOW(),
    metadata         JSONB DEFAULT '{}'::jsonb
);

CREATE TABLE tickets (
    ticket_id       TEXT PRIMARY KEY,
    account_id      TEXT REFERENCES accounts(account_id) ON DELETE SET NULL,
    order_id        TEXT REFERENCES orders(order_id) ON DELETE SET NULL,
    status          TEXT NOT NULL DEFAULT 'open'
                        CHECK (status IN ('open', 'pending_review', 'resolved', 'closed')),
    -- NOTE: 'escalated' is intentionally NOT a ticket status — escalation is
    -- tracked as a row in `actions`, referencing this ticket via ticket_id.
    -- A ticket can be open AND have a pending escalation action against it.
    category        TEXT,
    priority        TEXT CHECK (priority IN ('P1', 'P2', 'P3')),
    subject         TEXT,
    description     TEXT,
    resolution      TEXT,
    delay_hours     NUMERIC,
    carrier_fault   BOOLEAN DEFAULT FALSE,
    created_at      TIMESTAMPTZ DEFAULT NOW(),
    resolved_at     TIMESTAMPTZ,
    metadata        JSONB DEFAULT '{}'::jsonb
);

CREATE INDEX idx_orders_account_id   ON orders(account_id);
CREATE INDEX idx_orders_status       ON orders(status);
CREATE INDEX idx_tickets_account_id  ON tickets(account_id);
CREATE INDEX idx_tickets_order_id    ON tickets(order_id);
CREATE INDEX idx_tickets_status      ON tickets(status);
CREATE INDEX idx_tickets_category    ON tickets(category);
CREATE INDEX idx_tickets_created_at  ON tickets(created_at);

-- ============================================================
-- Action store (mocked state-changing actions — escalations,
-- ticket updates, follow-up tasks)
-- ============================================================

CREATE TABLE actions (
    id              UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    action_id       TEXT UNIQUE NOT NULL,
    action_type     TEXT NOT NULL
                        CHECK (action_type IN ('create_escalation', 'update_ticket', 'create_follow_up_task')),
    status          TEXT NOT NULL DEFAULT 'pending_confirmation'
                        CHECK (status IN ('pending_confirmation', 'confirmed', 'executed', 'rejected')),
    session_id      TEXT NOT NULL,
    requested_by    TEXT,
    account_id      TEXT REFERENCES accounts(account_id) ON DELETE SET NULL,
    ticket_id       TEXT REFERENCES tickets(ticket_id) ON DELETE SET NULL,  -- NEW: real FK, not buried in payload
    payload         JSONB NOT NULL DEFAULT '{}'::jsonb,
    payload_hash    TEXT NOT NULL,
    description     TEXT,
    result          JSONB,
    created_at      TIMESTAMPTZ DEFAULT NOW(),
    confirmed_at    TIMESTAMPTZ,
    executed_at     TIMESTAMPTZ
);

CREATE INDEX idx_actions_session     ON actions(session_id);
CREATE INDEX idx_actions_status      ON actions(status);
CREATE INDEX idx_actions_hash        ON actions(payload_hash);
CREATE INDEX idx_actions_account_id  ON actions(account_id);
CREATE INDEX idx_actions_ticket_id   ON actions(ticket_id);
CREATE INDEX idx_actions_type_status ON actions(action_type, status);

-- ============================================================
-- Audit log (append-only)
-- ============================================================

CREATE TABLE audit_log (
    id           UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    message_id   TEXT,
    session_id   TEXT NOT NULL,
    role         TEXT NOT NULL CHECK (role IN ('customer', 'ops_agent', 'ops_admin')),
    account_id   TEXT,
    tool_called  TEXT NOT NULL,
    inputs       JSONB DEFAULT '{}'::jsonb,
    outputs      JSONB DEFAULT '{}'::jsonb,
    decision     TEXT DEFAULT 'tool_executed',
    citations    TEXT[] DEFAULT '{}',
    created_at   TIMESTAMPTZ DEFAULT NOW()
);

CREATE INDEX idx_audit_session  ON audit_log(session_id);
CREATE INDEX idx_audit_message  ON audit_log(message_id);
CREATE INDEX idx_audit_created  ON audit_log(created_at);

-- ============================================================
-- Feedback loop
-- ============================================================

CREATE TABLE feedback (
    id          UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    message_id  TEXT NOT NULL,
    rating      INTEGER NOT NULL CHECK (rating IN (-1, 1)),
    session_id  TEXT,
    role        TEXT,
    created_at  TIMESTAMPTZ DEFAULT NOW()
);

CREATE TABLE low_trust_sources (
    id           UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    source_id    TEXT NOT NULL UNIQUE,
    source_type  TEXT DEFAULT 'historical_ticket',
    message_id   TEXT,
    added_at     TIMESTAMPTZ DEFAULT NOW()
);

-- ============================================================
-- Chat persistence
-- ============================================================

CREATE TABLE conversations (
    id          UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    session_id  TEXT NOT NULL,
    role        TEXT NOT NULL CHECK (role IN ('customer', 'ops_agent', 'ops_admin')),
    account_id  TEXT,
    title       TEXT,
    created_at  TIMESTAMPTZ DEFAULT NOW(),
    updated_at  TIMESTAMPTZ DEFAULT NOW()
);

CREATE TABLE messages (
    id          UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    conv_id     UUID REFERENCES conversations(id) ON DELETE CASCADE,
    role        TEXT NOT NULL CHECK (role IN ('user', 'assistant')),
    content     TEXT NOT NULL,
    metadata    JSONB DEFAULT '{}'::jsonb,
    created_at  TIMESTAMPTZ DEFAULT NOW()
);

CREATE INDEX idx_conversations_session_id     ON conversations(session_id);
CREATE INDEX idx_conversations_role_account   ON conversations(role, account_id);
CREATE INDEX idx_messages_conv_id             ON messages(conv_id);

-- ============================================================
-- Views: single source of truth for KPI numbers
-- Both the dashboard endpoint AND the chatbot's query_structured_data
-- entity="action" must read from these — no separate counting logic.
-- ============================================================

CREATE VIEW v_pending_escalations AS
SELECT
    a.action_id,
    a.ticket_id,
    a.account_id,
    acc.account_name,
    a.description,
    a.status,
    a.created_at
FROM actions a
LEFT JOIN accounts acc ON acc.account_id = a.account_id
WHERE a.action_type = 'create_escalation'
  AND a.status = 'pending_confirmation';

CREATE VIEW v_dashboard_kpis AS
SELECT
    (SELECT COUNT(*) FROM v_pending_escalations) AS pending_escalations,
    (SELECT COUNT(*) FROM tickets
        WHERE status = 'open'
        AND priority = 'P1'
        AND created_at < NOW() - INTERVAL '24 hours') AS sla_breaches_24h;
    -- Extend this with the same threshold logic proactive_detection.py uses —
    -- keep the Python job and this view computing the SAME definition of
    -- "breach," ideally by having the Python job read from this view too.

-- ============================================================
-- Row Level Security — enable consistently across all tables.
-- Backend uses the Supabase service-role key, which bypasses RLS by
-- design, so these policies are a safety net if a non-service key is
-- ever used (e.g. future direct client access) rather than the primary
-- access control layer. The primary access control layer stays in
-- query_structured_data.py, as noted in the architecture note.
-- ============================================================

ALTER TABLE accounts           ENABLE ROW LEVEL SECURITY;
ALTER TABLE orders             ENABLE ROW LEVEL SECURITY;
ALTER TABLE tickets            ENABLE ROW LEVEL SECURITY;
ALTER TABLE actions            ENABLE ROW LEVEL SECURITY;
ALTER TABLE audit_log          ENABLE ROW LEVEL SECURITY;
ALTER TABLE feedback           ENABLE ROW LEVEL SECURITY;
ALTER TABLE low_trust_sources  ENABLE ROW LEVEL SECURITY;
ALTER TABLE conversations      ENABLE ROW LEVEL SECURITY;
ALTER TABLE messages           ENABLE ROW LEVEL SECURITY;

CREATE POLICY service_role_all_accounts   ON accounts   FOR ALL USING (true) WITH CHECK (true);
CREATE POLICY service_role_all_orders     ON orders     FOR ALL USING (true) WITH CHECK (true);
CREATE POLICY service_role_all_tickets    ON tickets    FOR ALL USING (true) WITH CHECK (true);
CREATE POLICY service_role_all_actions    ON actions    FOR ALL USING (true) WITH CHECK (true);
CREATE POLICY service_role_all_audit      ON audit_log  FOR ALL USING (true) WITH CHECK (true);
CREATE POLICY service_role_all_feedback   ON feedback   FOR ALL USING (true) WITH CHECK (true);
CREATE POLICY service_role_all_lowtrust   ON low_trust_sources FOR ALL USING (true) WITH CHECK (true);
CREATE POLICY service_role_all_conversations ON conversations FOR ALL USING (true) WITH CHECK (true);
CREATE POLICY service_role_all_messages   ON messages   FOR ALL USING (true) WITH CHECK (true);
