# Product Note — ParcelPilot AI Support System

## Additional Client Problems Addressed
I chose to implement solutions for **both** additional client problems because they are deeply interconnected in B2B support operations. 

1. **Problem 1: Proactive Issue Detection** 
   We built a dedicated "Admin Dashboard" and a background job (`proactive_detection.py`) that scans the ticket and order database for anomalies. It detects SLA breaches, spikes in specific complaint categories, and cross-customer impact. This transforms the AI from a reactive Q&A bot into an operational command center.
   
2. **Problem 2: Trust and Reliability**
   In B2B, a confident hallucination is catastrophic. We addressed this deeply in the architecture:
   - **Confidence Badges**: The UI explicitly flags answers as `[CONFIRMED]` (found in high-tier docs), `[INFERRED]` (synthesized or calculated), or `[ESCALATING]`.
   - **Conflict Surface**: If the model retrieves contradictory policies (e.g., v2 vs v3), it does not guess; it halts and displays a "Source Conflict Detected" warning.
   - **Historical Ticket Quarantine**: The orchestrator is heavily penalised via prompt constraints and pre-processing if it attempts to assert historical ticket resolutions as ground truth.
   - **Prompt Injection Defense**: All incoming messages are pre-screened by Llama Prompt Guard 2 (a 22M-parameter classifier) before reaching the reasoning model. Injection attempts return a `blocked` status and are logged in the audit trail. The guard fails open to prevent service disruption.

## What I Left Out Intentionally
- **Complex Multi-Agent Frameworks (e.g. CrewAI, AutoGen)**: B2B support queries generally require *deep, constrained data access* rather than *complex multi-persona debates*. A robust single orchestrator with excellent tools is much faster, more deterministic, and easier to debug.
- **Complex Authentication**: We built a mocked RBAC middleware (`session.py`) rather than implementing full JWT/OAuth flows, as the core challenge was demonstrating *how* the AI respects those boundaries at the data layer, not setting up Auth0.

## What I Would Build Next
1. **Human-in-the-Loop Feedback Engine**: I would build a background job that analyzes the thumbs-up/down feedback and automatically flags specific document chunks in ChromaDB that consistently lead to poor answers.
2. **Predictive SLA Triage**: The proactive detection currently flags *existing* SLA breaches. Next step is predicting breaches based on carrier status updates before the customer even files a ticket.
3. **Structured Response Templates**: For routine tasks (like issuing a service credit), the AI should populate a strict JSON schema that maps directly to the UI components (e.g. a "Credit Approval Card") rather than just returning markdown text.

## Success Metric
**Primary Metric**: `Escalation Rate vs Resolution Accuracy`
In B2B support, absolute deflection rate is a vanity metric (it's easy to deflect by giving generic, unhelpful answers). The true measure of usefulness is: Out of the tickets the AI attempted to resolve, what percentage required subsequent human intervention within 48 hours, *and* were the automated resolutions factually correct against the contracts?
