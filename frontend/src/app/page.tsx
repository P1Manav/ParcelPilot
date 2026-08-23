"use client";

import { useState } from "react";
import { ChatInterface } from "@/components/ChatInterface";
import { AdminDashboard } from "@/components/AdminDashboard";
import { SessionContext } from "@/lib/api";
import Header from "@/components/ui/Header";

export default function Home() {
  const [activeTab, setActiveTab] = useState<'chat' | 'admin'>('chat');
  const [session, setSession] = useState<SessionContext>({
    role: 'ops_agent',
    account_id: null,
    user_id: 'user_123',
    session_id: 'session_' + Math.random().toString(36).substring(7),
  });

  return (
    <div className="flex flex-col h-screen w-full bg-cream text-navy overflow-hidden">
      <Header 
        session={session} 
        onSessionChange={setSession} 
        activeTab={activeTab} 
        onTabChange={setActiveTab} 
      />

      <div className="flex-1 relative h-full flex overflow-hidden">
        {activeTab === 'chat' && <ChatInterface session={session} />}
        {activeTab === 'admin' && <AdminDashboard session={session} />}
      </div>
    </div>
  );
}
