import pytest
from backend.agent.orchestrator import build_system_prompt
from backend.models.schemas import SessionContext, UserRole

def test_build_prompt_customer():
    session = SessionContext(role=UserRole.CUSTOMER, session_id="test", account_id="ACC-01")
    prompt = build_system_prompt(session)
    assert "You are the ParcelPilot AI Support Assistant" in prompt
    assert "Never expose data from other accounts" in prompt

def test_build_prompt_ops():
    session = SessionContext(role=UserRole.OPS_AGENT, session_id="test")
    prompt = build_system_prompt(session)
    assert "You are an internal ParcelPilot operations support agent" in prompt
