# ParcelPilot AI Support System

An enterprise-grade B2B customer support and operations AI system built for ParcelPilot.

## Overview
This repository contains the complete implementation of the ParcelPilot AI Support System, designed to handle both customer-facing queries and internal operations workflows. The system is built around a robust ReAct (Reasoning and Acting) agent architecture, strict data access controls, and explicit source reliability management.

## Key Features
1. **Multi-Persona Chat Interface**: Support for Customers, Ops Agents, and Ops Admins, with strict data isolation.
2. **Proactive Issue Detection**: Background jobs that scan for SLA breaches and cross-customer impact, surfaced in an Admin Operations Dashboard.
3. **Explicit Trust Management**: The system explicitly handles deprecated documents, identifies policy conflicts (e.g. general vs. customer-specific contracts), and flags historical data as potentially unreliable.
4. **Action Confirmation Gates**: The AI can stage state-changing actions (like escalating a ticket), but they are halted by a cryptographic hash gate and require explicit human confirmation in the UI before execution.
5. **Tool-Call Transparency**: The frontend exposes the AI's internal reasoning timeline and tool inputs/outputs, alongside document citations for every answer.

## Tech Stack
- **Backend**: Python, FastAPI, LiteLLM (Gemini 1.5 Flash / 3.1 Pro via proxy)
- **Data Layer**: ChromaDB (Vector Search for unstructured PDFs), Supabase (PostgreSQL for structured data)
- **Frontend**: Next.js 15, React, Tailwind CSS, Lucide Icons

## Setup Instructions

### 1. Environment Configuration
Copy the example environment file and fill in your keys:
```bash
cp .env.example .env
```
Ensure you have access to a Supabase project and provide the `SUPABASE_URL` and `SUPABASE_KEY`. Configure your `GEMINI_API_KEY`.

### 2. Database Initialization
Run the schema script in your Supabase SQL Editor:
- Open Supabase SQL Editor.
- Paste and execute the contents of `scripts/supabase_schema.sql`.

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
We have built a comprehensive 18-case regression suite that tests SLA calculations, contract overrides, cross-account access blocking, and escalation triggers.
Ensure the backend is running, then execute:
```bash
python -m eval.regression_tests
```

## Documentation
Please refer to the following documents for the assessment deliverables:
- `architecture-note.md`: Agent design, data handling, and trade-offs.
- `product-note.md`: Proactive detection, trust reliability, and future roadmap.
- `ai-tool-usage.md`: Details on the IDE and AI tools used.
