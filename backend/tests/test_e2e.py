import pytest
import httpx
import json
from pathlib import Path
from eval.regression_tests import run_single_test, load_test_cases
from backend.main import app

test_cases = load_test_cases()

@pytest.mark.asyncio
@pytest.mark.parametrize("test", test_cases, ids=lambda t: t["id"])
async def test_e2e_regression(test):
    # Using httpx.AsyncClient with the FastAPI app instance for in-memory testing
    import asyncio
    await asyncio.sleep(4) # Prevent rate limiting
    from httpx import ASGITransport
    async with httpx.AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        result = await run_single_test(client, test, "http://test")
        
        # Verify it passed
        assert result.passed, "\n".join(result.failures)
