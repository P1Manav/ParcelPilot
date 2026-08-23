import React from 'react';

interface FooterProps {
  status: 'operational' | 'degraded' | 'down';
  activeEscalations: number;
  avgResponseMs: number;
}

export default function Footer({ status, activeEscalations, avgResponseMs }: FooterProps) {
  const statusColor = status === 'operational' ? 'status-green' : status === 'degraded' ? 'status-amber' : 'status-red';
  const statusText = status === 'operational' ? 'All systems operational' : status === 'degraded' ? 'Degraded performance' : 'System outage';

  return (
    <footer className="px-6 py-2 border-t border-border bg-cream text-[10px] font-mono text-navy flex justify-between shrink-0 uppercase tracking-wider">
      <div className="flex items-center gap-2">
        <span className={`text-${statusColor}`}>●</span>
        <span>{statusText}</span>
      </div>
      <div className="flex items-center gap-4 text-navy-muted">
        <span>{activeEscalations} ACTIVE ESCALATIONS</span>
        <span>·</span>
        <span>AVG RESPONSE {avgResponseMs}ms</span>
      </div>
    </footer>
  );
}
