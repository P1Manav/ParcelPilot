"use client";

import { useEffect, useState } from "react";
import { api, SessionContext, AdminIssuesSummary } from "@/lib/api";
import { Play } from "lucide-react";
import { formatDistanceToNow } from "date-fns";
import Sidebar from "./ui/Sidebar";
import StatCard from "./ui/StatCard";
import Footer from "./ui/Footer";

export function AdminDashboard({ session, token }: { session: SessionContext; token: string }) {
  const [alerts, setAlerts] = useState<any[]>([]);
  const [summary, setSummary] = useState<AdminIssuesSummary>({
    sla_breaches_24h: 0,
    sla_approaching_24h: 0,
    pending_escalations: 0,
  });
  const [loading, setLoading] = useState(true);
  const [running, setRunning] = useState(false);
  const [selectedAlertId, setSelectedAlertId] = useState<string | null>(null);

  const fetchIssues = async () => {
    setLoading(true);
    try {
      const res = await api.getAdminIssues(token);
      setAlerts(res.alerts || []);
      if (res.summary) setSummary(res.summary);
      if (res.alerts?.length > 0) setSelectedAlertId(res.alerts[0].title);
    } catch (e) {
      console.error(e);
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    fetchIssues();
  }, []);

  const handleRunDetection = async () => {
    setRunning(true);
    try {
      const res = await api.runDetection(token);
      setAlerts(res.alerts || []);
      if (res.summary) setSummary(res.summary);
      if (res.alerts?.length > 0) setSelectedAlertId(res.alerts[0].title);
    } catch (e) {
      console.error(e);
    } finally {
      setRunning(false);
    }
  };

  const getSeverityColor = (severity: string) => {
    switch (severity.toLowerCase()) {
      case 'critical': return 'red';
      case 'high': return 'amber';
      case 'medium': return 'amber';
      default: return 'green';
    }
  };

  const sidebarItems = alerts.map(a => ({
    id: a.title,
    label: a.title,
    sublabel: formatDistanceToNow(new Date(a.detected_at), { addSuffix: true }),
    rightValue: (
      <span className={`text-status-${getSeverityColor(a.severity)}`}>● {a.severity.toUpperCase()}</span>
    )
  }));

  const selectedAlert = alerts.find(a => a.title === selectedAlertId);
  const criticalCount = alerts.filter(a => a.severity === 'critical').length;

  return (
    <div className="flex h-full w-full bg-cream overflow-hidden">
      
      {/* Sidebar */}
      <Sidebar 
        title="Flagged Issues"
        items={sidebarItems}
        activeId={selectedAlertId}
        onSelect={setSelectedAlertId}
      />

      {/* Main Content */}
      <div className="flex-1 flex flex-col min-w-0">
        <div className="flex-1 p-8 overflow-y-auto">
          
          <div className="flex justify-between items-center mb-8">
            <h1 className="font-playfair text-3xl font-bold text-navy">Operations Dashboard</h1>
            {session.role === 'ops_admin' && (
              <button 
                onClick={handleRunDetection}
                disabled={running}
                className="flex items-center gap-2 px-4 py-2 bg-navy hover:bg-navy/90 text-white rounded font-mono text-xs uppercase tracking-wider transition-colors disabled:opacity-50"
              >
                {running ? "Scanning..." : "Run Detection Scan"}
              </button>
            )}
          </div>

          {/* KPI Row (Gridlight) */}
          <div className="grid grid-cols-1 md:grid-cols-4 gap-6 mb-12">
            <StatCard 
              label="Total Active Issues" 
              value={alerts.length} 
              statusText={alerts.length > 0 ? "ATTENTION REQUIRED" : "ON TRACK"} 
              statusColor={alerts.length > 0 ? "amber" : "green"} 
            />
            <StatCard 
              label="Critical Alerts" 
              value={criticalCount} 
              statusText={criticalCount > 0 ? "BREACH IMMINENT" : "CLEANER THAN USUAL"} 
              statusColor={criticalCount > 0 ? "red" : "green"} 
            />
            <StatCard 
              label="SLA Breaches (24h)" 
              value={summary.sla_breaches_24h} 
              statusText={summary.sla_breaches_24h > 0 ? "BREACH DETECTED" : "WITHIN TARGET"} 
              statusColor={summary.sla_breaches_24h > 0 ? "red" : "green"} 
            />
            <StatCard 
              label="Escalations Pending" 
              value={summary.pending_escalations} 
              statusText={summary.pending_escalations > 0 ? "REQUIRES REVIEW" : "NONE PENDING"} 
              statusColor={summary.pending_escalations > 0 ? "amber" : "green"} 
            />
          </div>

          {/* Detail View (Admiralty chart / info block style) */}
          {selectedAlert ? (
            <div className="admiralty-card p-8">
              <div className="flex items-center gap-3 mb-4">
                <span className={`px-2 py-1 bg-status-${getSeverityColor(selectedAlert.severity)}/10 text-status-${getSeverityColor(selectedAlert.severity)} text-xs font-mono uppercase font-bold border border-status-${getSeverityColor(selectedAlert.severity)}/30 rounded`}>
                  {selectedAlert.severity}
                </span>
                <span className="text-navy-muted font-mono text-xs uppercase tracking-wider">
                  {formatDistanceToNow(new Date(selectedAlert.detected_at), { addSuffix: true })}
                </span>
              </div>
              
              <h2 className="font-playfair text-3xl font-bold mb-4">{selectedAlert.title}</h2>
              <p className="text-navy-muted mb-8 max-w-2xl text-sm leading-relaxed">
                {selectedAlert.description}
              </p>

              <div className="grid grid-cols-2 gap-8 pt-6 border-t border-border">
                {selectedAlert.affected_accounts?.length > 0 && (
                  <div>
                    <div className="font-mono text-xs uppercase tracking-wider text-navy-muted mb-3">Affected Accounts</div>
                    <div className="flex flex-col gap-2">
                      {selectedAlert.affected_accounts.map((acc: string) => (
                        <div key={acc} className="text-sm font-medium p-2 bg-surface border border-border/50 rounded">{acc}</div>
                      ))}
                    </div>
                  </div>
                )}
                
                {selectedAlert.affected_tickets?.length > 0 && (
                  <div>
                    <div className="font-mono text-xs uppercase tracking-wider text-navy-muted mb-3">Associated Tickets</div>
                    <div className="flex flex-col gap-2">
                      {selectedAlert.affected_tickets.map((tkt: string) => (
                        <div key={tkt} className="text-sm font-medium p-2 bg-surface border border-border/50 rounded text-teal hover:underline cursor-pointer">{tkt}</div>
                      ))}
                    </div>
                  </div>
                )}
              </div>
            </div>
          ) : (
            <div className="text-center py-20 text-navy-muted font-mono uppercase tracking-wider">
              {loading ? "Loading telemetry..." : "Select an issue from the sidebar"}
            </div>
          )}

        </div>

        {/* Stoke Footer */}
        <Footer 
          status={criticalCount > 0 ? "degraded" : "operational"} 
          activeEscalations={summary.pending_escalations} 
        />
      </div>
    </div>
  );
}
