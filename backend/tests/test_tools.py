import pytest
from unittest.mock import patch
from backend.agent.tools.search_documents import search_documents
from backend.models.schemas import SessionContext, UserRole

@patch("backend.agent.tools.search_documents._get_collection")
def test_search_documents_mocked(mock_get_collection):
    mock_collection = mock_get_collection.return_value
    mock_collection.count.return_value = 1
    mock_collection.query.return_value = {
        "documents": [["Test doc content"]],
        "metadatas": [[{"source_file": "01_Support_Policy_v3_CURRENT.pdf", "chunk_id": "test_chunk"}]],
        "distances": [[0.1]]
    }
    
    session = SessionContext(role=UserRole.CUSTOMER, session_id="test", account_id="ACC-01")
    result = search_documents("test query", session)
    
    assert result["total_found"] == 1
    assert result["chunks"][0]["content"] == "Test doc content"
