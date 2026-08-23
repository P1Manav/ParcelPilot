"use client";

import { PendingAction, api } from "@/lib/api";
import { ShieldAlert } from "lucide-react";
import { useState } from "react";

interface Props {
  action: PendingAction;
  sessionId: string;
  token: string;
  onComplete: (success: boolean, message: string) => void;
}

export function ConfirmationModal({ action, sessionId, token, onComplete }: Props) {
  const [loading, setLoading] = useState(false);

  const handleConfirm = async (confirm: boolean) => {
    setLoading(true);
    try {
      const res = await api.confirmAction(sessionId, action.payload_hash, confirm, token);
      onComplete(res.success, res.message);
    } catch (e: any) {
      onComplete(false, e.response?.data?.detail || e.message);
    } finally {
      setLoading(false);
    }
  };

  return (
    <div className="w-full admiralty-card border-l-4 border-l-status-amber mt-4 mb-2 overflow-hidden shadow-sm">
      <div className="bg-status-amber/10 text-status-amber p-3 flex items-center gap-2 font-mono text-[10px] tracking-wider uppercase font-bold border-b border-border">
        <ShieldAlert size={14} />
        ACTION REQUIRES CONFIRMATION
      </div>
      
      <div className="p-5">
        <h4 className="font-semibold text-lg mb-3 font-playfair">{action.description}</h4>
        
        <div className="bg-surface border border-border p-3 rounded font-mono text-xs text-navy-muted mb-4 overflow-x-auto shadow-inner">
          <div className="text-[10px] mb-1 uppercase tracking-wider">Payload:</div>
          <pre>{JSON.stringify(action.payload, null, 2)}</pre>
        </div>

        <div className="flex gap-3 justify-end">
          <button
            onClick={() => handleConfirm(false)}
            disabled={loading}
            className="px-4 py-2 rounded font-mono text-xs uppercase tracking-wider font-bold border border-border hover:bg-cream text-navy-muted disabled:opacity-50 transition-colors"
          >
            Cancel
          </button>
          <button
            onClick={() => handleConfirm(true)}
            disabled={loading}
            className="px-4 py-2 rounded font-mono text-xs uppercase tracking-wider font-bold bg-status-amber text-white hover:bg-status-amber/90 shadow-sm disabled:opacity-50 transition-colors"
          >
            {loading ? "Executing..." : "Confirm & Execute"}
          </button>
        </div>
      </div>
    </div>
  );
}
