import React from 'react';

interface StatCardProps {
  label: string;
  value: string | number;
  statusText: string;
  statusColor: 'green' | 'amber' | 'red' | 'gray';
}

export default function StatCard({ label, value, statusText, statusColor }: StatCardProps) {
  return (
    <div className="admiralty-card p-5 flex flex-col justify-between min-w-[200px]">
      <div className="text-[10px] font-mono text-navy-muted uppercase tracking-wider">{label}</div>
      <div className="font-playfair text-5xl font-bold my-4">{value}</div>
      <div className="flex items-center gap-2 text-[10px] font-mono uppercase">
        <span className={`text-status-${statusColor}`}>●</span>
        <span className="text-navy-muted truncate">{statusText}</span>
      </div>
    </div>
  );
}
