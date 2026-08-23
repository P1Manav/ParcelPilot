import React from 'react';

export interface SidebarItem {
  id: string;
  label: string;
  sublabel: string;
  rightValue: string | React.ReactNode;
}

interface SidebarProps {
  title: string;
  items: SidebarItem[];
  activeId: string | null;
  onSelect: (id: string) => void;
}

export default function Sidebar({ title, items, activeId, onSelect }: SidebarProps) {
  return (
    <aside className="w-80 border-r border-border bg-cream flex flex-col h-full shrink-0">
      <div className="px-4 py-3 border-b border-border font-mono text-xs uppercase tracking-wider text-navy-muted shrink-0">
        {title}
      </div>
      <div className="flex-1 overflow-y-auto scrollbar-hide">
        {items.map(item => (
          <div 
            key={item.id}
            onClick={() => onSelect(item.id)}
            className={`px-4 py-3 border-b border-border/50 cursor-pointer flex justify-between items-center transition-colors hover:bg-surface ${activeId === item.id ? 'bg-surface border-l-2 border-l-teal' : 'border-l-2 border-l-transparent'}`}
          >
            <div className="flex flex-col gap-1 overflow-hidden pr-2">
              <div className="text-sm font-medium text-navy truncate">{item.label}</div>
              <div className="text-xs text-navy-muted truncate">{item.sublabel}</div>
            </div>
            <div className="font-mono text-xs font-bold shrink-0">
              {item.rightValue}
            </div>
          </div>
        ))}
        {items.length === 0 && (
          <div className="p-4 text-sm text-navy-muted text-center italic">
            No items found.
          </div>
        )}
      </div>
    </aside>
  );
}
