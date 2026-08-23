import React from 'react';
import { LogOut, ShieldCheck } from 'lucide-react';
import { AuthUser } from '@/lib/api';

interface HeaderProps {
  auth: AuthUser;
  onLogout: () => void;
  activeTab: 'chat' | 'admin';
  onTabChange: (tab: 'chat' | 'admin') => void;
}

export default function Header({ auth, onLogout, activeTab, onTabChange }: HeaderProps) {
  const dateStr = new Date().toLocaleDateString('en-GB', { day: 'numeric', month: 'short', year: 'numeric' }).toUpperCase();

  const roleBadgeClass = {
    ops_admin: 'text-status-red',
    ops_agent: 'text-status-amber',
    customer: 'text-teal',
  }[auth.role] ?? 'text-navy';

  const roleLabel = {
    ops_admin: 'OPS ADMIN',
    ops_agent: 'OPS AGENT',
    customer: 'CUSTOMER',
  }[auth.role] ?? auth.role.toUpperCase();

  return (
    <header className="flex justify-between items-center px-6 py-3 border-b border-border bg-surface text-xs font-mono uppercase shrink-0">
      <div className="flex items-center gap-3">
        <span className="text-status-green">● LIVE</span>
        <span className="text-navy-muted">· {dateStr} · SUPPORT CONSOLE</span>

        <div className="flex gap-1 ml-6 bg-cream p-1 rounded-sm border border-border">
          <button
            id="tab-chat"
            className={`px-3 py-1 transition-colors ${activeTab === 'chat' ? 'bg-surface border border-border text-teal' : 'text-navy-muted'}`}
            onClick={() => onTabChange('chat')}
          >
            Chat
          </button>
          {auth.role !== 'customer' && (
            <button
              id="tab-admin"
              className={`px-3 py-1 transition-colors ${activeTab === 'admin' ? 'bg-surface border border-border text-teal' : 'text-navy-muted'}`}
              onClick={() => onTabChange('admin')}
            >
              Admin
            </button>
          )}
        </div>
      </div>

      <div className="flex items-center gap-5 text-navy-muted">
        {/* Authenticated user display — read-only, derived from JWT */}
        <div className="flex items-center gap-2">
          <ShieldCheck size={12} className="text-navy-muted" />
          <span className="text-navy-muted">{auth.username}</span>
        </div>

        <div className="flex items-center gap-2">
          <span>ROLE:</span>
          <span className={`font-bold ${roleBadgeClass}`}>{roleLabel}</span>
        </div>

        {auth.account_id && (
          <div className="flex items-center gap-2">
            <span>ACC:</span>
            <span className="text-navy font-bold">{auth.account_id.toUpperCase()}</span>
          </div>
        )}

        {/* Logout — role changes require re-login */}
        <button
          id="logout-btn"
          onClick={onLogout}
          title="Logout — role switching requires re-authentication"
          className="flex items-center gap-1.5 text-navy-muted hover:text-status-red transition-colors ml-2"
        >
          <LogOut size={13} />
          <span>Logout</span>
        </button>
      </div>
    </header>
  );
}
