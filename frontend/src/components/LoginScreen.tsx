"use client";

import { useState } from "react";
import { Bot, Lock, LogIn, Eye, EyeOff } from "lucide-react";
import { api, AuthUser, storeAuth } from "@/lib/api";

interface LoginScreenProps {
  onLogin: (auth: AuthUser) => void;
}

export function LoginScreen({ onLogin }: LoginScreenProps) {
  const [username, setUsername] = useState("");
  const [password, setPassword] = useState("");
  const [showPassword, setShowPassword] = useState(false);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const DEMO_USERS = [
    { username: "ops_admin", password: "Admin123!", role: "OPS ADMIN", badge: "bg-status-red/10 text-status-red border-status-red/30" },
    { username: "ops_agent1", password: "Agent123!", role: "OPS AGENT", badge: "bg-status-amber/10 text-status-amber border-status-amber/30" },
    { username: "northstar_user", password: "North123!", role: "NORTHSTAR", badge: "bg-teal/10 text-teal border-teal/30" },
    { username: "lumenworks_user", password: "Lumen123!", role: "LUMENWORKS", badge: "bg-teal/10 text-teal border-teal/30" },
    { username: "echovalley_user", password: "Echo123!", role: "ECHOVALLEY", badge: "bg-teal/10 text-teal border-teal/30" },
  ];

  const handleLogin = async (e?: React.FormEvent) => {
    e?.preventDefault();
    if (!username.trim() || !password.trim() || loading) return;
    setLoading(true);
    setError(null);
    try {
      const auth = await api.login(username.trim(), password.trim());
      storeAuth(auth);
      onLogin(auth);
    } catch (err: any) {
      setError(err.response?.data?.detail || "Invalid username or password");
    } finally {
      setLoading(false);
    }
  };

  const fillDemo = (u: string, p: string) => {
    setUsername(u);
    setPassword(p);
    setError(null);
  };

  return (
    <div className="h-screen w-full bg-cream py-12 px-6 overflow-y-auto flex flex-col items-center">
      <div className="mt-4 w-full max-w-sm flex flex-col items-center">
        {/* Logo */}
        <div className="mb-8 flex flex-col items-center gap-3">
          <div className="w-12 h-12 rounded-full bg-navy text-white flex items-center justify-center shadow-md">
            <Bot size={24} />
          </div>
          <div className="text-center">
            <div className="font-mono text-[10px] uppercase tracking-[0.25em] text-navy-muted mb-1">ParcelPilot</div>
            <h1 className="font-playfair text-2xl font-bold text-navy">AI Support Console</h1>
          </div>
        </div>

        {/* Login card */}
        <div className="admiralty-card w-full p-8 shadow-lg">
        <div className="flex items-center gap-2 mb-6">
          <Lock size={14} className="text-navy-muted" />
          <span className="font-mono text-[10px] uppercase tracking-wider text-navy-muted">Secure Login</span>
        </div>

        <form onSubmit={handleLogin} className="space-y-4">
          <div>
            <label className="font-mono text-[10px] uppercase tracking-wider text-navy-muted block mb-1.5">
              Username
            </label>
            <input
              id="login-username"
              type="text"
              value={username}
              onChange={(e) => setUsername(e.target.value)}
              placeholder="Enter username"
              autoComplete="username"
              className="w-full bg-cream border border-border rounded-md px-3 py-2.5 text-sm font-sans text-navy placeholder-navy-muted focus:outline-none focus:border-teal focus:ring-1 focus:ring-teal transition-all"
              disabled={loading}
            />
          </div>

          <div>
            <label className="font-mono text-[10px] uppercase tracking-wider text-navy-muted block mb-1.5">
              Password
            </label>
            <div className="relative">
              <input
                id="login-password"
                type={showPassword ? "text" : "password"}
                value={password}
                onChange={(e) => setPassword(e.target.value)}
                placeholder="Enter password"
                autoComplete="current-password"
                className="w-full bg-cream border border-border rounded-md px-3 py-2.5 pr-10 text-sm font-sans text-navy placeholder-navy-muted focus:outline-none focus:border-teal focus:ring-1 focus:ring-teal transition-all"
                disabled={loading}
              />
              <button
                type="button"
                onClick={() => setShowPassword(!showPassword)}
                className="absolute right-3 top-1/2 -translate-y-1/2 text-navy-muted hover:text-navy"
              >
                {showPassword ? <EyeOff size={14} /> : <Eye size={14} />}
              </button>
            </div>
          </div>

          {error && (
            <div className="bg-status-red/10 border border-status-red/30 rounded px-3 py-2 text-status-red text-xs font-mono">
              {error}
            </div>
          )}

          <button
            id="login-submit"
            type="submit"
            disabled={!username.trim() || !password.trim() || loading}
            className="w-full bg-teal text-white font-mono text-xs uppercase tracking-wider py-3 rounded-md hover:bg-teal-hover disabled:opacity-50 disabled:cursor-not-allowed transition-colors flex items-center justify-center gap-2"
          >
            {loading ? (
              <span className="animate-pulse">Authenticating…</span>
            ) : (
              <>
                <LogIn size={14} />
                Sign In
              </>
            )}
          </button>
        </form>
      </div>

      {/* Demo credentials */}
      <div className="mt-6 w-full max-w-sm">
        <div className="font-mono text-[9px] uppercase tracking-wider text-navy-muted text-center mb-3">
          Demo Credentials
        </div>
        <div className="space-y-2">
          {DEMO_USERS.map((u) => (
            <button
              key={u.username}
              onClick={() => fillDemo(u.username, u.password)}
              className="w-full admiralty-card px-3 py-2 flex items-center justify-between hover:border-teal transition-colors"
            >
              <div className="text-left">
                <div className="font-mono text-[10px] text-navy">{u.username}</div>
                <div className="font-mono text-[9px] text-navy-muted">{u.password}</div>
              </div>
              <span className={`font-mono text-[8px] uppercase tracking-wider px-2 py-0.5 rounded border ${u.badge}`}>
                {u.role}
              </span>
            </button>
          ))}
        </div>
      </div>
      </div>
    </div>
  );
}
