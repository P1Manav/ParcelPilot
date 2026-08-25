# ParcelPilot AI Support System

**Hosted app: https://parcel-pilot-rho.vercel.app/**
An enterprise-grade B2B customer support and operations AI system built for ParcelPilot.

## Overview
This repository contains the complete implementation of the ParcelPilot AI Support System, designed to handle both customer-facing queries and internal operations workflows. The system is built around a genuine ReAct (Reasoning and Acting) agent architecture using Llama 3.3 70B (via Groq) function calling, strict data access controls, and explicit source reliability management. A Llama Prompt Guard 2 (22M classifier) pre-screens all incoming messages for prompt injection before they reach the reasoning model.

## Key Features
1. **Multi-Persona Chat Interface**: Gated mock login for 5 demo users across 3 roles, with strict data isolation.
2. **Genuine Agentic Reasoning**: Multi-step Llama 3.3 70B function-calling loop (via Groq) — no keyword matching, no hardcoded answers.
3. **Chat Persistence**: Conversations stored in Supabase, with New Chat / Delete, and page-reload restoration.
4. **Proactive Issue Detection**: Background jobs that scan for SLA breaches and cross-customer impact, surfaced in an Admin Operations Dashboard.
5. **Explicit Trust Management**: Deprecated documents, policy conflicts (general vs. customer-specific contracts), and historical data are all surfaced and flagged explicitly.
6. **Action Confirmation Gates**: The AI can stage state-changing actions (escalations, ticket updates), but they require explicit human confirmation via a cryptographic hash gate in the UI.
7. **Tool-Call Transparency**: The frontend exposes the AI's internal reasoning timeline and tool inputs/outputs, alongside document citations for every answer.

## Tech Stack
- **Backend**: Python, FastAPI, groq (Llama 3.3 70B via Groq API + Llama Prompt Guard 2 input screening)
- **Data Layer**: ChromaDB (Vector Search for unstructured PDFs), Supabase (PostgreSQL for structured data)
- **Frontend**: Next.js 15, React, Tailwind CSS, Lucide Icons
- **Auth**: Gated mock login with bcrypt-hashed passwords + JWT sessions

## Mock Credentials

> **Important**: This is a demo/assessment system. Credentials are developer-controlled and documented here so graders can test each role.

| Username | Password | Role | Account |
|---|---|---|---|
| `ops_admin` | `Admin123!` | OPS ADMIN | (all accounts) |
| `ops_agent1` | `Agent123!` | OPS AGENT | (all accounts) |
| `northstar_user` | `North123!` | CUSTOMER | northstar |
| `lumenworks_user` | `Lumen123!` | CUSTOMER | lumenworks |
| `echovalley_user` | `Echo123!` | CUSTOMER | echovalley |

To switch roles, log out and log in as a different user. Roles cannot be changed via the UI without re-authentication.

### Role Capability Matrix

| Capability | CUSTOMER | OPS AGENT | OPS ADMIN |
|---|---|---|---|
| Use Chat / Perform Actions via Chat | ✅ (Own account only) | ✅ (All accounts) | ✅ (All accounts) |
| Access Admin Dashboard | ❌ | ✅ (Reduced view) | ✅ (Full view) |
| View Flagged Issues (GET /admin/issues) | ❌ | ✅ | ✅ |
| View Stale Docs (GET /admin/stale-docs) | ❌ | ✅ | ✅ |
| View Audit Log (GET /admin/audit-log) | ❌ | ✅ (Own activity only) | ✅ (All activity) |
| View Action Log (GET /admin/actions) | ❌ | ✅ | ✅ |
| Trigger Detection Scan (POST /admin/run-detection) | ❌ | ❌ | ✅ |
| View Cross-Account Data (GET /data/accounts) | ❌ | ❌ | ✅ |

## Setup Instructions

### 1. Environment Configuration
Copy the example environment file and fill in your keys:
```bash
cp .env.example .env
```
Ensure you have access to a Supabase project and provide the `SUPABASE_URL` and `SUPABASE_SERVICE_ROLE_KEY`. Configure your `GROQ_API_KEY` (get one free at [console.groq.com](https://console.groq.com)).

For the JWT secret, set `JWT_SECRET` to any strong random string. The default dev value is set in `.env.example`.

For **eval/testing mode** (bypasses JWT requirement so the eval suite works without logging in):
```
DISABLE_AUTH=true
```

### 2. Database Initialization
Run both schema scripts in your Supabase SQL Editor:
1. `scripts/supabase_schema.sql` — core tables (accounts, orders, tickets, audit_log, etc.)
2. `scripts/supabase_schema_v2.sql` — chat persistence (conversations, messages)

### 3. Backend Setup
Install Python dependencies:
```bash
pip install -r requirements.txt
```

### 4. Data Ingestion
Place the candidate data pack (6 PDFs, 1 Excel file) into the `AI Agent Assessment - Candidate Pack/` folder at the root. Then run the one-shot ingestion script:
```bash
python scripts/ingest_all.py
```
This will parse, chunk, and embed the PDFs into a local ChromaDB, and upload the structured data to Supabase.

### 5. Running the Application
**Terminal 1 (Backend)**
```bash
uvicorn backend.main:app --reload
```
Runs the FastAPI server on `http://localhost:8000`.

**Terminal 2 (Frontend)**
```bash
cd frontend
npm install
npm run dev
```
Runs the Next.js app on `http://localhost:3000`.

## Evaluation Suite
We have built a comprehensive regression suite covering 5 categories: functional reasoning, access control, action flow, data integrity, and prompt injection security.

> **Note**: Run the eval suite with `DISABLE_AUTH=true` in `.env` so it doesn't require a login token. Groq's free tier allows 30 RPM, so `--delay 2` is sufficient.

```bash
# Set DISABLE_AUTH=true in .env first

# Full suite run across all 5 categories
python -m eval.regression_runner --host http://localhost:8000 --delay 2

# Run a single category (e.g., security)
python -m eval.regression_runner --type security

# List available categories
python -m eval.regression_runner --list-types
```

The eval suite tests the real agentic path — including Prompt Guard screening for the security category. Results are honest; the system has no knowledge of its own test questions.

## Deployment

### Backend (Render / Fly.io / Railway)
The backend includes a `Dockerfile` that will automatically install all dependencies and run Uvicorn.
1. Deploy the repository to your preferred platform using the Dockerfile.
2. Set the following required environment variables on the deployed service:
   - `GROQ_API_KEY` — from [console.groq.com](https://console.groq.com)
   - `GROQ_MODEL=llama-3.3-70b-versatile` (optional override)
   - `SUPABASE_URL`
   - `SUPABASE_SERVICE_ROLE_KEY`
   - `CORS_ORIGINS=<frontend hosted URL>`
   - `JWT_SECRET=<your strong random secret>`
   - `DISABLE_AUTH=false`
3. The server will automatically run on the port provided by the environment (`$PORT`).

### Frontend (Vercel)
The Next.js frontend deploys natively to Vercel without any special configuration.
1. Connect your GitHub repository to Vercel.
2. Set the following environment variable in the Vercel project settings:
   - `NEXT_PUBLIC_API_URL=<backend hosted URL>`
3. Deploy the application.

## Documentation
Please refer to the following documents for the assessment deliverables:
- `architecture-note.md`: Agent design, data handling, trade-offs, and an honest account of the deterministic-router approach that was tried and reverted.
- `product-note.md`: Proactive detection, trust reliability, and future roadmap.
- `ai-tool-usage.md`: Details on the IDE and AI tools used.
