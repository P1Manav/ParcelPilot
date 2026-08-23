import React from 'react';
import { SessionContext } from '@/lib/api';

interface HeaderProps {
  session: SessionContext;
  onSessionChange: (session: SessionContext) => void;
  activeTab: 'chat' | 'admin';
  onTabChange: (tab: 'chat' | 'admin') => void;
}

export default function Header({ session, onSessionChange, activeTab, onTabChange }: HeaderProps) {
  const dateStr = new Date().toLocaleDateString('en-GB', { day: 'numeric', month: 'short', year: 'numeric' }).toUpperCase();
  
  return (
    <header className="flex justify-between items-center px-6 py-3 border-b border-border bg-surface text-xs font-mono uppercase shrink-0">
      <div className="flex items-center gap-3">
        <span className="text-status-green">● LIVE</span>
        <span className="text-navy-muted">· {dateStr} · SUPPORT CONSOLE</span>
        
        <div className="flex gap-1 ml-6 bg-cream p-1 rounded-sm border border-border">
          <button 
            className={`px-3 py-1 transition-colors ${activeTab === 'chat' ? 'bg-surface border border-border text-teal' : 'text-navy-muted'}`}
            onClick={() => onTabChange('chat')}
          >
            Chat
          </button>
          <button 
            className={`px-3 py-1 transition-colors ${activeTab === 'admin' ? 'bg-surface border border-border text-teal' : 'text-navy-muted'}`}
            onClick={() => onTabChange('admin')}
          >
            Admin
          </button>
        </div>
      </div>
      
      <div className="flex items-center gap-4 text-navy-muted">
        <div className="flex items-center gap-2">
          <span>ROLE:</span>
          <select 
            value={session.role}
            onChange={(e) => onSessionChange({...session, role: e.target.value as any, account_id: e.target.value === 'customer' ? 'northstar' : null})}
            className="bg-transparent border-b border-border text-navy outline-none cursor-pointer"
          >
            <option value="ops_agent">OPS AGENT</option>
            <option value="ops_admin">OPS ADMIN</option>
            <option value="customer">CUSTOMER</option>
          </select>
        </div>

        {session.role === 'customer' && (
          <div className="flex items-center gap-2">
            <span>ACC:</span>
            <select 
              value={session.account_id || ''}
              onChange={(e) => onSessionChange({...session, account_id: e.target.value})}
              className="bg-transparent border-b border-border text-navy outline-none cursor-pointer"
            >
              <option value="northstar">NORTHSTAR</option>
              <option value="lumenworks">LUMENWORKS</option>
              <option value="echovalley">ECHOVALLEY</option>
            </select>
          </div>
        )}
      </div>
    </header>
  );
}
