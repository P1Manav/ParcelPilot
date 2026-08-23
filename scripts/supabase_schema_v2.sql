-- ============================================================
-- ParcelPilot AI Support System — Full Supabase Schema (v1 + v2)
-- Run this entire script in your Supabase SQL Editor
-- ============================================================

-- Enable UUID extension
CREATE EXTENSION IF NOT EXISTS "uuid-ossp";

-- ============================================================
-- Core Data Tables (loaded from xlsx)
-- ============================================================

CREATE TABLE IF NOT EXISTS accounts (
    account_id TEXT PRIMARY KEY,
    account_name TEXT,
    account_tier TEXT,
    contact_email TEXT,
    contract_type TEXT,
    created_at TIMESTAMPTZ,
    metadata JSONB DEFAULT '{}'::jsonb
);

CREATE TABLE IF NOT EXISTS orders (
    order_id TEXT PRIMARY KEY,
    account_id TEXT REFERENCES accounts(account_id) ON DELETE SET NULL,
    status TEXT,
    carrier TEXT,
    service_type TEXT,
    scheduled_pickup TIMESTAMPTZ,
    actual_pickup TIMESTAMPTZ,
    destination TEXT,
    origin TEXT,
    created_at TIMESTAMPTZ DEFAULT NOW(),
    metadata JSONB DEFAULT '{}'::jsonb
);

CREATE TABLE IF NOT EXISTS tickets (
    ticket_id TEXT PRIMARY KEY,
    account_id TEXT REFERENCES accounts(account_id) ON DELETE SET NULL,
    order_id TEXT REFERENCES orders(order_id) ON DELETE SET NULL,
    status TEXT DEFAULT 'open',
    category TEXT,
    priority TEXT,
    subject TEXT,
    description TEXT,
    resolution TEXT,
    delay_hours NUMERIC,
    carrier_fault BOOLEAN DEFAULT FALSE,
    created_at TIMESTAMPTZ DEFAULT NOW(),
    resolved_at TIMESTAMPTZ,
    metadata JSONB DEFAULT '{}'::jsonb
);

-- Indexes for common query patterns
CREATE INDEX IF NOT EXISTS idx_orders_account_id ON orders(account_id);
CREATE INDEX IF NOT EXISTS idx_tickets_account_id ON tickets(account_id);
CREATE INDEX IF NOT EXISTS idx_tickets_order_id ON tickets(order_id);
CREATE INDEX IF NOT EXISTS idx_tickets_status ON tickets(status);
CREATE INDEX IF NOT EXISTS idx_tickets_category ON tickets(category);
CREATE INDEX IF NOT EXISTS idx_tickets_created_at ON tickets(created_at);

-- ============================================================
-- Action Store (mocked state-changing actions)
-- ============================================================

CREATE TABLE IF NOT EXISTS actions (
    id UUID PRIMARY KEY DEFAULT uuid_generate_v4(),
    action_id TEXT UNIQUE,
    session_id TEXT NOT NULL,
    action_type TEXT NOT NULL,
    payload JSONB NOT NULL DEFAULT '{}'::jsonb,
    payload_hash TEXT NOT NULL,
    description TEXT,
    status TEXT NOT NULL DEFAULT 'pending_confirmation',
    -- status: pending_confirmation | confirmed | executed | rejected
    requested_by TEXT,
    account_id TEXT,
    created_at TIMESTAMPTZ DEFAULT NOW(),
    confirmed_at TIMESTAMPTZ,
    executed_at TIMESTAMPTZ,
    result JSONB
);

CREATE INDEX IF NOT EXISTS idx_actions_session ON actions(session_id);
CREATE INDEX IF NOT EXISTS idx_actions_status ON actions(status);
CREATE INDEX IF NOT EXISTS idx_actions_hash ON actions(payload_hash);

-- ============================================================
-- Audit Log (append-only)
-- ============================================================

CREATE TABLE IF NOT EXISTS audit_log (
    id UUID PRIMARY KEY DEFAULT uuid_generate_v4(),
    message_id TEXT,
    session_id TEXT NOT NULL,
    role TEXT NOT NULL,
    account_id TEXT,
    tool_called TEXT NOT NULL,
    inputs JSONB DEFAULT '{}'::jsonb,
    outputs JSONB DEFAULT '{}'::jsonb,
    decision TEXT DEFAULT 'tool_executed',
    citations TEXT[] DEFAULT '{}',
    created_at TIMESTAMPTZ DEFAULT NOW()
);

CREATE INDEX IF NOT EXISTS idx_audit_session ON audit_log(session_id);
CREATE INDEX IF NOT EXISTS idx_audit_message ON audit_log(message_id);
CREATE INDEX IF NOT EXISTS idx_audit_created ON audit_log(created_at);

-- ============================================================
-- Feedback Loop
-- ============================================================

CREATE TABLE IF NOT EXISTS feedback (
    id UUID PRIMARY KEY DEFAULT uuid_generate_v4(),
    message_id TEXT NOT NULL,
    rating INTEGER NOT NULL CHECK (rating IN (-1, 1)),
    session_id TEXT,
    role TEXT,
    created_at TIMESTAMPTZ DEFAULT NOW()
);

CREATE TABLE IF NOT EXISTS low_trust_sources (
    id UUID PRIMARY KEY DEFAULT uuid_generate_v4(),
    source_id TEXT NOT NULL,
    source_type TEXT DEFAULT 'historical_ticket',
    message_id TEXT,
    added_at TIMESTAMPTZ DEFAULT NOW(),
    UNIQUE(source_id)
);


-- ============================================================
-- V2 SCHEMA ADDITIONS (Chat Persistence)
-- ============================================================

-- Conversations table: one record per chat session
CREATE TABLE IF NOT EXISTS conversations (
    id          uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    session_id  text NOT NULL,
    role        text NOT NULL,
    account_id  text,
    title       text,                          -- Auto-populated from first user message
    created_at  timestamptz DEFAULT now(),
    updated_at  timestamptz DEFAULT now()
);

CREATE INDEX IF NOT EXISTS idx_conversations_session_id ON conversations(session_id);
CREATE INDEX IF NOT EXISTS idx_conversations_role_account ON conversations(role, account_id);

-- Messages table: one record per chat turn (user or assistant)
CREATE TABLE IF NOT EXISTS messages (
    id          uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    conv_id     uuid REFERENCES conversations(id) ON DELETE CASCADE,
    role        text NOT NULL,               -- 'user' | 'assistant'
    content     text NOT NULL,
    metadata    jsonb DEFAULT '{}'::jsonb,  -- citations, tool_calls, confidence, pending_action
    created_at  timestamptz DEFAULT now()
);

CREATE INDEX IF NOT EXISTS idx_messages_conv_id ON messages(conv_id);

-- Enable Row Level Security (open for backend service role — same pattern as other tables)
ALTER TABLE conversations ENABLE ROW LEVEL SECURITY;
ALTER TABLE messages ENABLE ROW LEVEL SECURITY;

-- Policy: allow service role full access (same pattern as existing tables)
CREATE POLICY "service_role_all_conversations"
    ON conversations FOR ALL
    USING (true)
    WITH CHECK (true);

CREATE POLICY "service_role_all_messages"
    ON messages FOR ALL
    USING (true)
    WITH CHECK (true);
