"use client";

import { useState, useRef, useEffect, useCallback } from "react";
import {
  Send, ThumbsUp, ThumbsDown, User, Bot, AlertTriangle,
  CheckCircle, HelpCircle, Plus, Trash2, MessageSquare
} from "lucide-react";
import {
  api, ChatMessage, ChatResponse, SessionContext, AuthUser,
  Conversation, ConversationMessage
} from "@/lib/api";
import { ToolCallTimeline } from "./ToolCallTimeline";
import { ConfirmationModal } from "./ConfirmationModal";
import ReactMarkdown from 'react-markdown';
import remarkGfm from 'remark-gfm';

interface DisplayMessage {
  role: 'user' | 'assistant';
  content: string;
  id?: string;
  responseMetadata?: ChatResponse;
  actionResult?: { success: boolean; message: string };
}

interface ChatInterfaceProps {
  session: SessionContext;
  auth: AuthUser;
}

export function ChatInterface({ session, auth }: ChatInterfaceProps) {
  const [conversations, setConversations] = useState<Conversation[]>([]);
  const [activeConvId, setActiveConvId] = useState<string | null>(null);
  const [messages, setMessages] = useState<DisplayMessage[]>([{
    role: "assistant",
    content: "Hello. I am the ParcelPilot AI Support Assistant. How can I help you today?",
    id: "init",
  }]);
  const [input, setInput] = useState("");
  const [loading, setLoading] = useState(false);
  const [convLoading, setConvLoading] = useState(false);
  const messagesEndRef = useRef<HTMLDivElement>(null);

  const scrollToBottom = () => {
    messagesEndRef.current?.scrollIntoView({ behavior: "smooth" });
  };

  useEffect(() => { scrollToBottom(); }, [messages, loading]);

  // Load conversation list on mount and when session changes
  const loadConversations = useCallback(async () => {
    try {
      const convs = await api.listConversations(auth.token);
      setConversations(convs);
      // Restore last active conversation from localStorage
      const storedConvId = localStorage.getItem(`pp_conv_${session.role}_${session.account_id || ''}`);
      if (storedConvId && convs.find(c => c.id === storedConvId)) {
        await openConversation(storedConvId);
      }
    } catch (e) {
      // Silently fail — conversation list is non-critical
    }
  }, [auth.token, session.role, session.account_id]);

  useEffect(() => {
    loadConversations();
  }, [loadConversations]);

  const openConversation = async (convId: string) => {
    setConvLoading(true);
    try {
      const { messages: rawMessages } = await api.getConversationMessages(convId, auth.token);
      const displayMessages: DisplayMessage[] = rawMessages.map(m => ({
        role: m.role as 'user' | 'assistant',
        content: m.content,
        id: m.id,
        responseMetadata: m.role === 'assistant' ? {
          answer: m.content,
          confidence: m.metadata?.confidence || 'inferred',
          citations: m.metadata?.citations || [],
          tool_calls: m.metadata?.tool_calls || [],
          conflicts_detected: m.metadata?.conflicts_detected || [],
          pending_action: m.metadata?.pending_action || null,
          message_id: m.id,
        } : undefined,
      }));
      setMessages(displayMessages.length > 0 ? displayMessages : [{
        role: "assistant",
        content: "Hello. I am the ParcelPilot AI Support Assistant. How can I help you today?",
        id: "init",
      }]);
      setActiveConvId(convId);
      localStorage.setItem(`pp_conv_${session.role}_${session.account_id || ''}`, convId);
    } catch (e) {
      console.error("Failed to load conversation", e);
    } finally {
      setConvLoading(false);
    }
  };

  const handleNewChat = async () => {
    try {
      const { id } = await api.createConversation(auth.token);
      setActiveConvId(id);
      localStorage.setItem(`pp_conv_${session.role}_${session.account_id || ''}`, id);
      setMessages([{
        role: "assistant",
        content: "Hello. I am the ParcelPilot AI Support Assistant. How can I help you today?",
        id: "init",
      }]);
      // Refresh sidebar
      const convs = await api.listConversations(auth.token);
      setConversations(convs);
    } catch (e) {
      console.error("Failed to create conversation", e);
    }
  };

  const handleDeleteConversation = async (convId: string, e: React.MouseEvent) => {
    e.stopPropagation();
    try {
      await api.deleteConversation(convId, auth.token);
      const convs = conversations.filter(c => c.id !== convId);
      setConversations(convs);
      // If we deleted the active conversation, start a new one
      if (convId === activeConvId) {
        localStorage.removeItem(`pp_conv_${session.role}_${session.account_id || ''}`);
        setActiveConvId(null);
        setMessages([{
          role: "assistant",
          content: "Hello. I am the ParcelPilot AI Support Assistant. How can I help you today?",
          id: "init",
        }]);
      }
    } catch (e) {
      console.error("Failed to delete conversation", e);
    }
  };

  const handleSend = async () => {
    if (!input.trim() || loading) return;

    const userMsg = input;
    setInput("");

    // Ensure we have an active conversation
    let currentConvId = activeConvId;
    if (!currentConvId) {
      try {
        const { id } = await api.createConversation(auth.token);
        currentConvId = id;
        setActiveConvId(id);
        localStorage.setItem(`pp_conv_${session.role}_${session.account_id || ''}`, id);
      } catch (e) {
        // Continue without persistence if conv creation fails
      }
    }

    const newHistory = [...messages, { role: "user" as const, content: userMsg, id: Date.now().toString() }];
    setMessages(newHistory);
    setLoading(true);

    try {
      const cleanHistory = messages.map(m => ({ role: m.role, content: m.content }));
      const res = await api.chat(userMsg, cleanHistory, session, auth.token, currentConvId || undefined);

      const updatedMessages = [...newHistory, {
        role: "assistant" as const,
        content: res.answer,
        id: res.message_id,
        responseMetadata: res,
      }];
      setMessages(updatedMessages);

      // Refresh conversation list to update titles / ordering
      const convs = await api.listConversations(auth.token);
      setConversations(convs);
    } catch (e: any) {
      setMessages([...newHistory, {
        role: "assistant" as const,
        content: `Error: ${e.response?.data?.detail || e.message}`,
        id: Date.now().toString(),
      }]);
    } finally {
      setLoading(false);
    }
  };

  const handleFeedback = async (messageId: string, rating: number) => {
    if (!messageId || messageId === 'init') return;
    try {
      await api.submitFeedback(messageId, rating, session, auth.token);
      alert(rating === 1 ? "Thank you for the feedback!" : "Feedback recorded. We will review the sources.");
    } catch (e) {
      console.error("Feedback error", e);
    }
  };

  const renderConfidenceBadge = (confidence?: string) => {
    if (!confidence) return null;
    if (confidence === 'confirmed') {
      return <span className="inline-flex items-center gap-1 px-2 py-0.5 rounded text-[10px] uppercase font-bold bg-status-green/10 text-status-green border border-status-green/30 font-mono"><CheckCircle size={10} /> Confirmed</span>;
    }
    if (confidence === 'inferred') {
      return <span className="inline-flex items-center gap-1 px-2 py-0.5 rounded text-[10px] uppercase font-bold bg-status-amber/10 text-status-amber border border-status-amber/30 font-mono"><HelpCircle size={10} /> Inferred</span>;
    }
    if (confidence === 'escalating') {
      return <span className="inline-flex items-center gap-1 px-2 py-0.5 rounded text-[10px] uppercase font-bold bg-status-red/10 text-status-red border border-status-red/30 font-mono"><AlertTriangle size={10} /> Escalating</span>;
    }
    return null;
  };

  return (
    <div className="flex h-full w-full bg-cream overflow-hidden">

      {/* Conversation Sidebar */}
      <aside className="w-64 shrink-0 bg-surface border-r border-border flex flex-col">
        <div className="p-4 border-b border-border flex items-center justify-between">
          <span className="font-mono text-[10px] uppercase tracking-wider text-navy-muted">Conversations</span>
          <button
            id="new-chat-btn"
            onClick={handleNewChat}
            title="New Chat"
            className="flex items-center gap-1 text-teal hover:text-teal-hover transition-colors font-mono text-[10px] uppercase tracking-wider"
          >
            <Plus size={13} />
            New
          </button>
        </div>

        <div className="flex-1 overflow-y-auto">
          {conversations.length === 0 && (
            <div className="p-4 text-center">
              <MessageSquare size={20} className="mx-auto text-navy-muted mb-2 opacity-40" />
              <p className="font-mono text-[9px] text-navy-muted uppercase tracking-wider">No conversations yet</p>
            </div>
          )}
          {conversations.map(conv => (
            <div
              key={conv.id}
              onClick={() => openConversation(conv.id)}
              className={`group px-4 py-3 cursor-pointer border-b border-border transition-colors flex items-start gap-2
                ${activeConvId === conv.id ? 'bg-cream border-l-2 border-l-teal' : 'hover:bg-cream/70'}`}
            >
              <MessageSquare size={12} className="mt-0.5 shrink-0 text-navy-muted" />
              <div className="flex-1 min-w-0">
                <div className="font-sans text-[12px] text-navy truncate leading-tight">
                  {conv.title || "New conversation"}
                </div>
                <div className="font-mono text-[9px] text-navy-muted mt-0.5">
                  {new Date(conv.updated_at).toLocaleDateString()}
                </div>
              </div>
              <button
                id={`delete-conv-${conv.id}`}
                onClick={(e) => handleDeleteConversation(conv.id, e)}
                className="opacity-0 group-hover:opacity-100 transition-opacity text-navy-muted hover:text-status-red shrink-0"
                title="Delete conversation"
              >
                <Trash2 size={11} />
              </button>
            </div>
          ))}
        </div>
      </aside>

      {/* Main Chat Area */}
      <div className="flex-1 flex flex-col min-w-0 bg-cream/50 relative">
        {convLoading ? (
          <div className="flex-1 flex items-center justify-center">
            <div className="font-mono text-xs uppercase tracking-wider text-navy-muted animate-pulse">Loading conversation…</div>
          </div>
        ) : (
          <div className="flex-1 overflow-y-auto p-8 space-y-6">
            {messages.map((msg, i) => (
              <div key={i} className={`flex ${msg.role === 'user' ? 'justify-end' : 'justify-start'}`}>
                <div className={`flex gap-3 max-w-[85%] ${msg.role === 'user' ? 'flex-row-reverse' : 'flex-row'}`}>
                  {/* Avatar */}
                  <div className={`w-8 h-8 rounded-full flex items-center justify-center shrink-0 mt-1
                    ${msg.role === 'user' ? 'bg-teal text-white' : 'bg-navy text-white'}`}>
                    {msg.role === 'user' ? <User size={16} /> : <Bot size={16} />}
                  </div>

                  {/* Message Content */}
                  <div className="flex flex-col gap-1 min-w-0">
                    {msg.role === 'assistant' && msg.responseMetadata && (
                      <div className="flex items-center gap-2 mb-1">
                        {renderConfidenceBadge(msg.responseMetadata.confidence)}
                      </div>
                    )}

                    <div className={`p-4 rounded-lg text-[15px] leading-relaxed font-sans
                      ${msg.role === 'user'
                        ? 'bg-navy text-white shadow-md whitespace-pre-wrap'
                        : 'admiralty-card text-navy shadow-sm'}`}>
                      {msg.role === 'user' ? (
                        msg.content
                      ) : (
                        <ReactMarkdown
                          remarkPlugins={[remarkGfm]}
                          components={{
                            p: ({node, ...props}) => <p className="mb-4 last:mb-0" {...props} />,
                            strong: ({node, ...props}) => <strong className="font-bold" {...props} />,
                            ul: ({node, ...props}) => <ul className="list-disc pl-5 mb-4 last:mb-0" {...props} />,
                            ol: ({node, ...props}) => <ol className="list-decimal pl-5 mb-4 last:mb-0" {...props} />,
                            li: ({node, ...props}) => <li className="mb-1" {...props} />,
                            h1: ({node, ...props}) => <h1 className="text-lg font-bold mb-3 mt-5 first:mt-0" {...props} />,
                            h2: ({node, ...props}) => <h2 className="text-md font-bold mb-2 mt-4 first:mt-0" {...props} />,
                            h3: ({node, ...props}) => <h3 className="text-base font-bold mb-2 mt-3 first:mt-0" {...props} />,
                            pre: ({node, ...props}: any) => <pre className="bg-black/10 p-3 rounded text-[13px] font-mono overflow-x-auto mb-4 last:mb-0" {...props} />,
                            code: ({node, className, ...props}: any) => <code className={`bg-black/10 px-1.5 py-0.5 rounded text-[13px] font-mono ${className || ''}`} {...props} />,
                            a: ({node, ...props}) => <a className="text-teal hover:underline font-semibold" {...props} />,
                          }}
                        >
                          {msg.content}
                        </ReactMarkdown>
                      )}
                    </div>

                    {/* AI Tools & Action UI */}
                    {msg.role === 'assistant' && msg.responseMetadata && (
                      <div className="w-full mt-2">

                        {/* Tool Timeline */}
                        <ToolCallTimeline toolCalls={msg.responseMetadata.tool_calls} />

                        {/* Citation Chips */}
                        {msg.responseMetadata.citations && msg.responseMetadata.citations.length > 0 && (
                          <div className="flex flex-wrap gap-2 mt-2">
                            {msg.responseMetadata.citations.map((cit, idx) => (
                              <div key={idx} className="bg-surface/80 backdrop-blur-md border border-border rounded-[14px] px-3 py-1.5 flex flex-col justify-center shadow-sm">
                                <div className="font-mono text-[8px] uppercase tracking-wider text-navy-muted text-center mb-0.5">Citation</div>
                                <div className="font-playfair text-sm font-bold text-navy text-center">{cit}</div>
                              </div>
                            ))}
                          </div>
                        )}

                        {/* Confirmation Modal */}
                        {msg.responseMetadata.pending_action && !msg.actionResult && (
                          <ConfirmationModal
                            action={msg.responseMetadata.pending_action}
                            sessionId={session.session_id}
                            token={auth.token}
                            onComplete={(success, message) => {
                              const newMessages = [...messages];
                              newMessages[i].actionResult = { success, message };
                              setMessages(newMessages);
                            }}
                          />
                        )}

                        {/* Action Result */}
                        {msg.actionResult && (
                          <div className={`mt-3 p-3 rounded-md text-sm font-medium border font-mono uppercase tracking-wider
                            ${msg.actionResult.success
                              ? 'bg-status-green/10 border-status-green/30 text-status-green'
                              : 'bg-status-red/10 border-status-red/30 text-status-red'}`}>
                            {msg.actionResult.message}
                          </div>
                        )}

                        {/* Feedback Footer */}
                        <div className="flex items-center justify-end mt-2 text-navy-muted">
                          <div className="flex gap-2 shrink-0 ml-4 bg-surface rounded-full border border-border shadow-sm p-1">
                            <button onClick={() => handleFeedback(msg.id!, 1)} className="hover:text-status-green p-1.5 rounded-full hover:bg-cream transition-colors">
                              <ThumbsUp size={14} />
                            </button>
                            <button onClick={() => handleFeedback(msg.id!, -1)} className="hover:text-status-red p-1.5 rounded-full hover:bg-cream transition-colors">
                              <ThumbsDown size={14} />
                            </button>
                          </div>
                        </div>

                        {/* Conflict Warnings */}
                        {msg.responseMetadata.conflicts_detected && msg.responseMetadata.conflicts_detected.length > 0 && (
                          <div className="mt-3 p-4 bg-status-amber/10 border border-status-amber/30 rounded text-status-amber text-xs flex gap-3 shadow-sm">
                            <AlertTriangle size={16} className="shrink-0 mt-0.5" />
                            <div>
                              <span className="font-bold font-mono uppercase tracking-wider text-[10px] block mb-1">Source Conflict Detected</span>
                              <ul className="list-disc pl-4 space-y-1">
                                {msg.responseMetadata.conflicts_detected.map((conf, idx) => (
                                  <li key={idx}>{conf}</li>
                                ))}
                              </ul>
                            </div>
                          </div>
                        )}
                      </div>
                    )}
                  </div>
                </div>
              </div>
            ))}

            {loading && (
              <div className="flex gap-3">
                <div className="w-8 h-8 rounded-full bg-navy text-white flex items-center justify-center shrink-0 mt-1">
                  <Bot size={16} />
                </div>
                <div className="p-4 rounded-lg admiralty-card flex gap-1 items-center">
                  <div className="w-2 h-2 bg-navy-muted rounded-full animate-bounce"></div>
                  <div className="w-2 h-2 bg-navy-muted rounded-full animate-bounce" style={{ animationDelay: '0.2s' }}></div>
                  <div className="w-2 h-2 bg-navy-muted rounded-full animate-bounce" style={{ animationDelay: '0.4s' }}></div>
                </div>
              </div>
            )}
            <div ref={messagesEndRef} />
          </div>
        )}

        {/* Input Area */}
        <div className="p-6 bg-cream border-t border-border">
          <div className="max-w-4xl mx-auto flex gap-3 relative">
            <input
              id="chat-input"
              type="text"
              value={input}
              onChange={(e) => setInput(e.target.value)}
              onKeyDown={(e) => e.key === 'Enter' && handleSend()}
              placeholder="Ask the support assistant…"
              className="flex-1 bg-surface border border-border shadow-sm rounded-lg pl-4 pr-16 py-4 text-sm focus:outline-none focus:border-teal focus:ring-1 focus:ring-teal transition-all text-navy placeholder-navy-muted font-sans"
              disabled={loading}
            />
            <button
              id="send-btn"
              onClick={handleSend}
              disabled={!input.trim() || loading}
              className="absolute right-2 top-2 bottom-2 aspect-square bg-teal text-white font-bold rounded-md hover:bg-teal-hover disabled:opacity-50 disabled:cursor-not-allowed transition-colors flex items-center justify-center shadow-sm"
            >
              <Send size={16} />
            </button>
          </div>
        </div>
      </div>
    </div>
  );
}
