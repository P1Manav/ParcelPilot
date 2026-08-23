"use client";

import { useState, useRef, useEffect } from "react";
import { Send, ThumbsUp, ThumbsDown, User, Bot, AlertTriangle, CheckCircle, HelpCircle } from "lucide-react";
import { api, ChatMessage, ChatResponse, SessionContext } from "@/lib/api";
import { ToolCallTimeline } from "./ToolCallTimeline";
import { ConfirmationModal } from "./ConfirmationModal";
import Sidebar from "./ui/Sidebar";

export function ChatInterface({ session }: { session: SessionContext }) {
  const [messages, setMessages] = useState<(ChatMessage & { 
    responseMetadata?: ChatResponse, 
    id?: string,
    actionResult?: { success: boolean, message: string }
  })[]>([{
    role: "assistant",
    content: "Hello. I am the ParcelPilot AI Support Assistant. How can I help you today?",
    id: "init",
  }]);
  const [input, setInput] = useState("");
  const [loading, setLoading] = useState(false);
  const messagesEndRef = useRef<HTMLDivElement>(null);

  const scrollToBottom = () => {
    messagesEndRef.current?.scrollIntoView({ behavior: "smooth" });
  };

  useEffect(() => {
    scrollToBottom();
  }, [messages, loading]);

  const handleSend = async () => {
    if (!input.trim() || loading) return;

    const userMsg = input;
    setInput("");
    
    const newHistory = [...messages, { role: "user" as const, content: userMsg, id: Date.now().toString() }];
    setMessages(newHistory);
    setLoading(true);

    try {
      const cleanHistory = messages.map(m => ({ role: m.role, content: m.content }));
      const res = await api.chat(userMsg, cleanHistory, session);
      
      setMessages([...newHistory, {
        role: "assistant",
        content: res.answer,
        id: res.message_id,
        responseMetadata: res,
      }]);
    } catch (e: any) {
      setMessages([...newHistory, {
        role: "assistant",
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
      await api.submitFeedback(messageId, rating, session);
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

  const sidebarItems = [
    { id: '1', label: 'TKT-8291', sublabel: 'Delivery delay inquiry', rightValue: <span className="text-status-green">● OPEN</span> },
    { id: '2', label: 'TKT-8290', sublabel: 'Address change request', rightValue: <span className="text-status-gray">● RESOLVED</span> },
  ];

  return (
    <div className="flex h-full w-full bg-cream overflow-hidden">
      
      {/* Sidebar */}
      <Sidebar 
        title="Recent Tickets"
        items={sidebarItems}
        activeId="1"
        onSelect={() => {}}
      />

      <div className="flex-1 flex flex-col min-w-0 bg-cream/50 relative">
        {/* Chat Area */}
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
                  
                  <div className={`p-4 rounded-lg text-[15px] leading-relaxed whitespace-pre-wrap font-sans
                    ${msg.role === 'user' 
                      ? 'bg-navy text-white shadow-md' 
                      : 'admiralty-card text-navy shadow-sm'}`}>
                    {msg.content}
                  </div>

                  {/* AI Tools & Action UI */}
                  {msg.role === 'assistant' && msg.responseMetadata && (
                    <div className="w-full mt-2">
                      
                      {/* Tool Timeline (Aqua Gel chips) */}
                      <ToolCallTimeline toolCalls={msg.responseMetadata.tool_calls} />
                      
                      {/* Aqua Gel Citation Chips */}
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

        {/* Input Area */}
        <div className="p-6 bg-cream border-t border-border">
          <div className="max-w-4xl mx-auto flex gap-3 relative">
            <input
              type="text"
              value={input}
              onChange={(e) => setInput(e.target.value)}
              onKeyDown={(e) => e.key === 'Enter' && handleSend()}
              placeholder="Ask the support assistant..."
              className="flex-1 bg-surface border border-border shadow-sm rounded-lg pl-4 pr-16 py-4 text-sm focus:outline-none focus:border-teal focus:ring-1 focus:ring-teal transition-all text-navy placeholder-navy-muted font-sans"
              disabled={loading}
            />
            <button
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
