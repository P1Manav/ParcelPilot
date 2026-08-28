# Architecture Note — ParcelPilot AI Support System

## Agent Design
The system uses a single orchestrating agent pattern built around a genuine ReAct (Reasoning and Acting) loop, leveraging the Llama 3.3 70B model via the `groq` SDK (OpenAI-compatible client). The orchestrator handles natural language requests by planning its tool usage, executing tools, observing results, and deciding if further tools are required. We specifically chose a single orchestrator with a deep tool-calling loop (up to 8 steps) rather than a complex multi-agent system because the primary bottleneck in B2B support is usually data access and context assembly, not disparate personas.

## Tool Design
The agent is equipped with three primary tools:
1. **`search_documents`**: A Retrieval-Augmented Generation (RAG) tool using ChromaDB to semantic search over unstructured PDFs (policies, SOPs, agreements).
2. **`query_structured_data`**: A structured lookup tool that can execute safe, read-only queries against Supabase to fetch account entitlements, order details, and ticket history.
3. **`perform_action`**: A state-changing tool designed to securely stage actions like escalations or ticket updates. The model can only *stage* an action — execution requires an explicit human confirmation signal through the `/confirm-action` HTTP route.

All tools operate under strict schema validation (using Pydantic) to ensure inputs from the LLM match expected formats before execution.

## Document and Structured-Data Handling
- **Unstructured Data (PDFs)**: Ingested locally using `sentence-transformers/all-MiniLM-L6-v2` and stored in ChromaDB. Metadata (e.g., tier, source type) is injected to allow the `source_authority.py` module to filter by account and rank conflicting sources.
- **Structured Data (Excel)**: Normalised and loaded into Supabase PostgreSQL tables. Queries are constrained to read-only operations within `query_structured_data`.
- **Access Control**: Data boundaries are enforced hard at the tool level, not just by prompt engineering. The `session` context is injected into every tool call. If a `customer` attempts to query another account, the Python tool explicitly blocks the query by appending a parameterized filter at the query layer — this cannot be bypassed by a model prompt injection.

## Source Reliability and Conflict Handling
This directly addresses the "Trust and Reliability" problem. We built a dedicated `source_authority.py` module:
- **Explicit Hierarchies**: The code knows that "Enterprise Agreements" > "SOPs" > "General Policies" > "Deprecated Policies" > "Historical Tickets".
- **Deprecation**: Documents tagged as `DEPRECATED` are aggressively filtered out of ChromaDB results unless the query explicitly asks for historical context.
- **Conflict Detection**: If multiple versions or conflicting policies are retrieved at the same tier, the orchestrator surfaces a conflict warning instead of synthesizing a single answer.
- **Low-Trust Flags**: Historical tickets are explicitly flagged as "Context Only — May Contain Incorrect Decisions".

### Prompt Injection Defense (Prompt Guard)
As an additional defense-in-depth layer, all incoming user messages are pre-screened by **Llama Prompt Guard 2** (a 22-million-parameter binary text classifier) before they reach the main reasoning model.

**Important architectural distinction**: Llama Prompt Guard 2 is a *classifier*, not a reasoning model. It has no chat capability, no tool-calling, and cannot replace or approximate the primary reasoning model. It returns a probability score (float 0.0–1.0) indicating the likelihood that a message is a prompt injection attempt. Scores above 0.5 are classified as injection and the message is blocked. It runs on the same Groq API but as a completely separate call with a 10s timeout.

**Why this matters for defense-in-depth**:
- The existing access-control-at-the-tool-layer approach (enforced in `_execute_tool()`) prevents the model from accessing cross-account data even if instructed to. This is the primary guard and cannot be bypassed by prompt text.
- Prompt Guard adds a *pre-reasoning* layer that catches explicit jailbreak/injection attempts (instruction overrides, role impersonation, system prompt exfiltration) before they consume reasoning model capacity at all.
- These are complementary, not redundant: tool-layer access control blocks unauthorized *data access*; Prompt Guard blocks *adversarial framing* that tries to subvert the model's behavior.

**Fail-open design**: If the Prompt Guard call fails for any reason (network error, quota, model unavailability), the system fails *open* — the message proceeds to normal processing. A broken safety layer must never take down the core product. All guard failures are logged server-side for monitoring.

**Audit trail**: Blocked messages are recorded in the `audit_log` table with `tool_called="prompt_guard"` and `blocked_reason="prompt_injection_detected"`, providing full visibility into attempts.

## Authentication and Session Management
The system uses a **gated mock auth** model appropriate for an assessment demo:
- **Login**: Users POST to `/auth/login` with a username and password. The server verifies against a bcrypt-hashed credential table and returns a signed JWT.
- **Session**: All subsequent API requests include the JWT as a `Bearer` token. The server decodes the token and derives the user's role and account_id from its claims — the client cannot override these.
- **No Free Role Selection**: The old "open dropdown for role/account" approach is replaced. Role changes require logging out and authenticating as a different user.
- **Eval Compatibility**: Setting `DISABLE_AUTH=true` in `.env` restores the legacy `X-Session-*` header approach so the automated eval suite runs without a token.

## Chat Persistence
Conversations and messages are stored in Supabase (`conversations` and `messages` tables). The frontend:
- Creates a new conversation record on first message or "New Chat"
- Sends `conv_id` with each chat request so the backend can persist the exchange
- Rehydrates the active conversation from `localStorage` on page reload
- Displays a conversation sidebar with delete support

## Rate Limiting and Reliability
The backend uses **Groq** as the inference provider. Groq's free tier allows up to 30 requests per minute (RPM), which is a ~6x improvement over the previous Gemini free tier (5 RPM / 20 per day) that was breaking eval runs.

**What we tried and why we changed course:**

An earlier commit ("Redesign processing flow to deterministic RAG to bypass rate limits") replaced the agentic loop with a hardcoded keyword-matching router. The motivation was to work around API rate limits during development. This approach was a significant mistake:

1. **It faked reasoning**: The router recognized its own test questions by matching exact phrases copied from `eval/cases/*.json`. This meant the evaluation suite was testing string-matching, not reasoning. The 18/18 pass rate was meaningless.
2. **It broke the confirmation gate**: `pending_action` was hardcoded to `None` on every response, so the `perform_action` tool was never reachable in the live flow.
3. **It hardcoded account identifiers** (`acc-999`, `northstar`, `lumenworks`) as if-conditions in the message text, producing incorrect access-control behavior for any query phrased differently from the test case.

The revert (now further improved with the Groq migration) restores genuine Llama 3.3 70B function calling with three legitimate rate-limit mitigations:
- **Retry-with-backoff**: Catches `groq.RateLimitError` (HTTP 429), retries up to 3 times with 2s / 4s / 8s delays.
- **Response cache**: A simple in-process dict keyed on `(sha256(message), role, account_id)` avoids redundant identical API calls during eval runs. This is a legitimate performance optimization — the cache is populated by the real reasoning path on first execution and only skips exact duplicate calls.
- **Eval delay flag**: The eval runner's `--delay` argument should be set to `--delay 2` or higher on free-tier Groq API keys, though at 30 RPM this is rarely needed.

## Major Technical Trade-offs
- **Lightweight orchestrator over LangChain**: This gives us precise control over the ReAct loop and confirmation gates, ensuring that `perform_action` actually halts and surfaces a payload to the UI for human confirmation.
- **Local Embeddings vs API Embeddings**: We used local `sentence-transformers` to reduce latency and API costs during indexing, as the dataset is relatively small.
- **Ephemeral Vector Store (ChromaDB) on Boot**: The local ChromaDB is ephemeral on our hosted Render backend, meaning it's wiped on every restart. We implemented a startup hook to rebuild the store (re-embed) on boot. This is a reasonable choice for a small, fixed 6-document corpus (rebuild is fast, adding only a few seconds to cold start). However, for a production system with a larger or frequently-changing document set, this should migrate to a persistent vector store (like Supabase pgvector, since Postgres is already in use) rather than re-embedding on every boot indefinitely.
- **Supabase for both structured data and persistence**: Reuses the existing client and RLS patterns across accounts, orders, tickets, audit log, conversations, and messages.
