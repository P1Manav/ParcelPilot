"""
Test escalation query for an ops_admin.
Ensures the chat model properly queries the 'action' entity for pending escalations
and the count matches the database.
"""

import pytest
from backend.models.schemas import SessionContext, UserRole
from backend.agent.orchestrator import run_agent
from backend.db.supabase_client import get_client

@pytest.mark.asyncio
async def test_ops_admin_escalation_query():
    # 1. Setup session
    session = SessionContext(
        session_id="test_ops_admin_session",
        account_id=None,
        role=UserRole.OPS_ADMIN,
    )
    
    # 2. Query DB to get real count
    client = get_client()
    result = client.table("v_pending_escalations").select("action_id", count="exact").execute()
    db_count = result.count if result.count is not None else len(result.data)

    # 3. Ask agent
    message = "show me the escalation that requires review"
    response = await run_agent(message, [], session)
    
    # 4. Verify tool call was made to query actions
    action_queries = [
        tc for tc in response.tool_calls
        if tc.tool_name == "query_structured_data" 
        and tc.inputs.get("entity") == "action"
    ]
    
    assert len(action_queries) > 0, "Agent failed to query the 'action' entity."
    
    # Check that status was queried
    filters = action_queries[0].inputs.get("filters", {})
    assert filters.get("status") == "pending_confirmation", f"Expected query status 'pending_confirmation', got {filters.get('status')}"
    
    # 5. Verify the model response contains the db_count
    # Note: if db_count is 0, the model should say 0. If it's > 0, it should mention the actual count.
    if db_count == 0:
        assert "0" in response.answer or "no " in response.answer.lower(), f"Expected to indicate 0 count: {response.answer}"
    else:
        assert str(db_count) in response.answer, f"Expected DB count ({db_count}) to be in response: {response.answer}"
