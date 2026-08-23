"use client";

import { useState, useEffect } from "react";
import { ChatInterface } from "@/components/ChatInterface";
import { AdminDashboard } from "@/components/AdminDashboard";
import { LoginScreen } from "@/components/LoginScreen";
import Header from "@/components/ui/Header";
import { AuthUser, authToSession, clearAuth, getStoredAuth } from "@/lib/api";

export default function Home() {
  const [auth, setAuth] = useState<AuthUser | null>(null);
  const [authChecked, setAuthChecked] = useState(false);
  const [activeTab, setActiveTab] = useState<'chat' | 'admin'>('chat');

  // On mount: attempt to rehydrate auth from localStorage
  useEffect(() => {
    const stored = getStoredAuth();
    if (stored) {
      setAuth(stored);
    }
    setAuthChecked(true);
  }, []);

  // Force chat tab for customers
  useEffect(() => {
    if (auth?.role === 'customer' && activeTab === 'admin') {
      setActiveTab('chat');
    }
  }, [auth, activeTab]);

  const handleLogin = (newAuth: AuthUser) => {
    setAuth(newAuth);
  };

  const handleLogout = () => {
    clearAuth();
    setAuth(null);
  };

  // Don't render until we've checked localStorage (avoids flash)
  if (!authChecked) {
    return (
      <div className="min-h-screen bg-cream flex items-center justify-center">
        <div className="font-mono text-xs uppercase tracking-wider text-navy-muted animate-pulse">
          Loading…
        </div>
      </div>
    );
  }

  // Show login screen if no auth
  if (!auth) {
    return <LoginScreen onLogin={handleLogin} />;
  }

  const session = authToSession(auth);

  return (
    <div className="flex flex-col h-screen w-full bg-cream text-navy overflow-hidden">
      <Header
        auth={auth}
        onLogout={handleLogout}
        activeTab={activeTab}
        onTabChange={setActiveTab}
      />

      <div className="flex-1 relative h-full flex overflow-hidden">
        {activeTab === 'chat' && (
          <ChatInterface
            session={session}
            auth={auth}
          />
        )}
        {activeTab === 'admin' && (
          <AdminDashboard session={session} token={auth.token} />
        )}
      </div>
    </div>
  );
}
