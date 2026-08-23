"use client";

import { ToolCallRecord } from "@/lib/api";

export function ToolCallTimeline({ toolCalls }: { toolCalls: ToolCallRecord[] }) {
  if (!toolCalls || toolCalls.length === 0) return null;

  return (
    <div className="flex flex-wrap gap-3 mt-3 mb-2">
      {toolCalls.map((tc, idx) => (
        <div key={idx} className="bg-surface/80 backdrop-blur-md border border-border rounded-[14px] px-4 py-2 flex flex-col justify-center shadow-sm">
          <div className="font-mono text-[10px] uppercase tracking-wider text-navy-muted mb-1 text-center">System Tool</div>
          <div className="font-playfair text-lg font-bold text-navy text-center">{tc.tool_name}</div>
        </div>
      ))}
    </div>
  );
}
