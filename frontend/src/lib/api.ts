import axios from 'axios';

const API_BASE_URL = process.env.NEXT_PUBLIC_API_URL || 'http://localhost:8000';

export interface SessionContext {
  role: 'customer' | 'ops_agent' | 'ops_admin';
  account_id: string | null;
  user_id: string;
  session_id: string;
}

export interface ChatMessage {
  role: 'user' | 'assistant';
  content: string;
}

export interface ToolCallRecord {
  tool_name: string;
  inputs: Record<string, any>;
  outputs: any;
  citations: string[];
}

export interface PendingAction {
  action_type: string;
  payload: Record<string, any>;
  payload_hash: string;
  description: string;
}

export interface ChatResponse {
  answer: string;
  confidence: 'confirmed' | 'inferred' | 'escalating';
  citations: string[];
  tool_calls: ToolCallRecord[];
  conflicts_detected: string[];
  pending_action: PendingAction | null;
  message_id: string;
}

export const api = {
  async chat(message: string, history: ChatMessage[], session: SessionContext): Promise<ChatResponse> {
    const res = await axios.post(`${API_BASE_URL}/chat`, {
      message,
      history,
      session,
    }, {
      headers: {
        'X-Session-Role': session.role,
        'X-Session-Account': session.account_id || '',
        'X-Session-User': session.user_id,
        'X-Session-Id': session.session_id,
      }
    });
    return res.data;
  },

  async confirmAction(session_id: string, payload_hash: string, confirm: boolean) {
    const res = await axios.post(`${API_BASE_URL}/confirm-action`, {
      session_id,
      payload_hash,
      confirm,
    });
    return res.data;
  },

  async submitFeedback(message_id: string, rating: number, session: SessionContext) {
    const res = await axios.post(`${API_BASE_URL}/feedback`, {
      message_id,
      rating,
      session,
    });
    return res.data;
  },

  async getAdminIssues(session: SessionContext) {
    const res = await axios.get(`${API_BASE_URL}/admin/issues`, {
      headers: {
        'X-Session-Role': session.role,
        'X-Session-Account': session.account_id || '',
        'X-Session-User': session.user_id,
        'X-Session-Id': session.session_id,
      }
    });
    return res.data;
  },

  async runDetection(session: SessionContext) {
    const res = await axios.post(`${API_BASE_URL}/admin/run-detection`, {}, {
      headers: {
        'X-Session-Role': session.role,
        'X-Session-Account': session.account_id || '',
        'X-Session-User': session.user_id,
        'X-Session-Id': session.session_id,
      }
    });
    return res.data;
  },

  async getAuditLog(session: SessionContext, limit = 50, offset = 0) {
    const res = await axios.get(`${API_BASE_URL}/admin/audit-log?limit=${limit}&offset=${offset}`, {
      headers: {
        'X-Session-Role': session.role,
        'X-Session-Account': session.account_id || '',
        'X-Session-User': session.user_id,
        'X-Session-Id': session.session_id,
      }
    });
    return res.data;
  },
};
