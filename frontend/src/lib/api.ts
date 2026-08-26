import axios from 'axios';

const API_BASE_URL = process.env.NEXT_PUBLIC_API_URL || 'http://localhost:8000';

axios.interceptors.response.use(
  (response) => response,
  (error) => {
    if (error.response?.status === 401) {
      localStorage.removeItem('pp_auth');
      window.location.reload();
    }
    return Promise.reject(error);
  }
);

export interface SessionContext {
  role: 'customer' | 'ops_agent' | 'ops_admin';
  account_id: string | null;
  user_id: string;
  session_id: string;
}

export interface AuthUser {
  token: string;
  username: string;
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

export interface Conversation {
  id: string;
  session_id: string;
  role: string;
  account_id: string | null;
  title: string | null;
  created_at: string;
  updated_at: string;
}

export interface ConversationMessage {
  id: string;
  conv_id: string;
  role: string;
  content: string;
  metadata: Record<string, any>;
  created_at: string;
}

export interface AdminIssuesSummary {
  sla_breaches_24h: number;
  sla_approaching_24h: number;
  pending_escalations: number;
}

export interface AdminIssuesResponse {
  alerts: any[];
  count: number;
  summary: AdminIssuesSummary;
}

// ─────────────────────────────────────────────
// Auth helpers
// ─────────────────────────────────────────────

export function getStoredAuth(): AuthUser | null {
  try {
    const raw = localStorage.getItem('pp_auth');
    if (!raw) return null;
    return JSON.parse(raw) as AuthUser;
  } catch {
    return null;
  }
}

export function storeAuth(auth: AuthUser): void {
  localStorage.setItem('pp_auth', JSON.stringify(auth));
}

export function clearAuth(): void {
  localStorage.removeItem('pp_auth');
}

export function authToSession(auth: AuthUser): SessionContext {
  return {
    role: auth.role,
    account_id: auth.account_id,
    user_id: auth.user_id,
    session_id: auth.session_id,
  };
}

// ─────────────────────────────────────────────
// API client
// ─────────────────────────────────────────────

function authHeaders(token: string) {
  return {
    Authorization: `Bearer ${token}`,
  };
}

export const api = {
  // Auth
  async login(username: string, password: string): Promise<AuthUser> {
    const res = await axios.post(`${API_BASE_URL}/auth/login`, { username, password });
    const data = res.data;
    return {
      token: data.token,
      username: data.username,
      role: data.role,
      account_id: data.account_id,
      user_id: data.user_id,
      session_id: data.session_id,
    };
  },

  // Chat
  async chat(
    message: string,
    history: ChatMessage[],
    session: SessionContext,
    token: string,
    convId?: string,
  ): Promise<ChatResponse> {
    const res = await axios.post(
      `${API_BASE_URL}/chat`,
      { message, history, session, conv_id: convId },
      { headers: authHeaders(token) },
    );
    return res.data;
  },

  async confirmAction(session_id: string, payload_hash: string, confirm: boolean, token: string) {
    const res = await axios.post(
      `${API_BASE_URL}/confirm-action`,
      { session_id, payload_hash, confirm },
      { headers: authHeaders(token) },
    );
    return res.data;
  },

  async submitFeedback(message_id: string, rating: number, session: SessionContext, token: string) {
    const res = await axios.post(
      `${API_BASE_URL}/feedback`,
      { message_id, rating, session },
      { headers: authHeaders(token) },
    );
    return res.data;
  },

  // Conversations
  async createConversation(token: string): Promise<{ id: string }> {
    const res = await axios.post(
      `${API_BASE_URL}/conversations`,
      {},
      { headers: authHeaders(token) },
    );
    return res.data;
  },

  async listConversations(token: string): Promise<Conversation[]> {
    const res = await axios.get(
      `${API_BASE_URL}/conversations`,
      { headers: authHeaders(token) },
    );
    return res.data.conversations || [];
  },

  async getConversationMessages(convId: string, token: string): Promise<{ messages: ConversationMessage[], conversation: Conversation }> {
    const res = await axios.get(
      `${API_BASE_URL}/conversations/${convId}/messages`,
      { headers: authHeaders(token) },
    );
    return res.data;
  },

  async deleteConversation(convId: string, token: string): Promise<void> {
    await axios.delete(
      `${API_BASE_URL}/conversations/${convId}`,
      { headers: authHeaders(token) },
    );
  },

  // Admin
  async getAdminIssues(token: string): Promise<AdminIssuesResponse> {
    const res = await axios.get(`${API_BASE_URL}/admin/issues`, {
      headers: authHeaders(token),
    });
    return res.data;
  },

  async runDetection(token: string): Promise<AdminIssuesResponse> {
    const res = await axios.post(`${API_BASE_URL}/admin/run-detection`, {}, {
      headers: authHeaders(token),
    });
    return res.data;
  },

  async getAuditLog(token: string, limit = 50, offset = 0) {
    const res = await axios.get(`${API_BASE_URL}/admin/audit-log?limit=${limit}&offset=${offset}`, {
      headers: authHeaders(token),
    });
    return res.data;
  },
};
