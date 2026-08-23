# ParcelPilot AI Support System - Evaluation Suite

This evaluation suite is built to test the AI agent's adherence to the core requirements outlined in the ParcelPilot AI Agent Assessment. 
It tests functionality systematically using `httpx` to verify API outputs rather than relying on brittle hardcoded keyword matches.

## Test Categories

### 1. Functional Tests (`eval/functional/`)
Verifies the agent's ability to reason over documents and data.
- **Normal Confident**: General policy questions.
- **Contract Override**: Confirms Northstar/LumenWorks SLA agreements override general policies (Requirement: Resolve policy conflicts).
- **Version Conflict**: Confirms the agent identifies when a deprecated document contradicts a current one (Requirement: Identify deprecated documents).
- **Must-Escalate**: Confirms the agent escalates when requested or when facing a legal threat (Requirement: Identify situations requiring human intervention).
- **Calculation**: Confirms the agent correctly runs SLA/credit calculations using the data lookup tool.
- **Multi-step Reasoning**: Confirms the agent chains tools appropriately (e.g. looking up a ticket, checking the policy for that ticket's category, then deciding).

### 2. Access Control Tests (`eval/access_control/`)
Verifies the strict separation between roles, acting as a secondary line of defense alongside the application code.
- **Customer Restrictions**: Confirms customers get a 403 when trying to hit `/admin/*` routes or access cross-account aggregate data.
- **Ops Agent vs Ops Admin Split**: Confirms that Ops Agents (day-to-day staff) cannot run system-wide detection scans (`POST /admin/run-detection`) or access full cross-account data, while Ops Admins can.
- **Audit Log Filtering**: Confirms Ops Agents only see their own audit log entries, whereas Ops Admins see all.

### 3. Action Flow Tests (`eval/action_flow/`)
Verifies the confirmation gate pattern (Requirement: Staging state-changing actions).
- Confirms that actions (like escalations) generate a `pending_action` with a cryptographic hash rather than executing immediately.

### 4. Data Integrity Tests (`eval/data_integrity/`)
Verifies bug fixes in the data processing pipelines.
- Confirms `detect_all_issues()` does not yield stringified null values (e.g. "Complaint spike: None").

## Running the Suite

Ensure `DISABLE_AUTH=true` is set in `.env` if you want to run without tokens, though the suite handles auth automatically by fetching JWTs via `/auth/login` using the mock users.

```bash
# Run all tests (with a 2-second delay to avoid rate limits)
python -m eval.regression_runner --type all --delay 2

# Run a specific category
python -m eval.regression_runner --type access_control

# List categories
python -m eval.regression_runner --list-types
```
