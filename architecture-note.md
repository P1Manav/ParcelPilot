# Architecture Note — ParcelPilot AI Support System

## Agent Design
The system uses a single orchestrating agent pattern built around a robust ReAct (Reasoning and Acting) loop, leveraging Gemini (via LiteLLM). The orchestrator handles natural language requests by planning its tool usage, executing tools, observing results, and deciding if further tools are required. We specifically chose a single orchestrator with a deep tool-calling loop rather than a complex multi-agent system because the primary bottleneck in B2B support is usually data access and context assembly, not disparate personas. 

## Tool Design
The agent is equipped with three primary tools:
1. **`search_documents`**: A Retrieval-Augmented Generation (RAG) tool using ChromaDB to semantic search over unstructured PDFs (policies, SOPs, agreements).
2. **`query_structured_data`**: A structured lookup tool that can execute safe, read-only SQL queries against Supabase to fetch account entitlements, order details, and ticket history.
3. **`perform_action`**: A state-changing tool designed to securely stage actions like escalations or ticket updates.

All tools operate under strict schema validation (using Pydantic) to ensure inputs from the LLM match expected formats before execution.

## Document and Structured-Data Handling
- **Unstructured Data (PDFs)**: Ingested locally using `sentence-transformers/all-MiniLM-L6-v2` and stored in ChromaDB. Metadata (e.g., tier, source type) is injected to allow the LLM or the tool logic to filter by account.
- **Structured Data (Excel)**: Normalised and loaded into Supabase PostgreSQL tables. We use raw SQL queries strictly constrained to `SELECT` operations within `query_structured_data`.
- **Access Control**: Data boundaries are enforced hard at the tool level, *not* just by prompt engineering. The `session` context is injected into every tool call. If a `customer` attempts to query another account, the Python tool explicitly blocks the query by appending a parameterized filter applied at the query layer.

## Source Reliability and Conflict Handling
This directly addresses the "Trust and Reliability" problem. We built a dedicated `source_authority.py` module:
- **Explicit Hierarchies**: The code knows that "Enterprise Agreements" > "SOPs" > "General Policies".
- **Deprecation**: Documents tagged as `DEPRECATED` are aggressively filtered out of the ChromaDB results unless the query explicitly asks for historical context.
- **Conflict Detection**: The agent checks the returned metadata from documents. If multiple versions or conflicting policies are retrieved, the orchestrator is forced to surface a conflict warning instead of hallucinating a synthesis.
- **Low-Trust Flags**: Historical tickets are explicitly flagged as "Context Only — May Contain Incorrect Decisions".

## Major Technical Trade-offs
- **LiteLLM / Gemini vs LangChain**: We opted for a custom, lightweight orchestrator over a heavy framework like LangChain. This gives us precise control over the ReAct loop and confirmation gates, ensuring that the `perform_action` tool actually halts the generation and returns a payload to the UI for human confirmation.
- **Local Embeddings vs API Embeddings**: We used local `sentence-transformers` to reduce latency and API costs during indexing, as the dataset is relatively small.
- **Raw SQL over ORM for AI Tools**: Giving the LLM the ability to write SQL (within safe, sandboxed boundaries) is much more flexible than writing dozens of rigid getter endpoints.
