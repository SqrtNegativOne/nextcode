import { useEffect, useState } from "react";
import { Database, RefreshCw, X } from "lucide-react";
import type { SyncOptions, SyncStatus } from "../types/domain";

interface SyncModalProps {
  open: boolean;
  onClose: () => void;
  status: SyncStatus | null;
  onTriggerSync: (options: SyncOptions) => Promise<void>;
}

export function SyncModal({ open, onClose, status, onTriggerSync }: SyncModalProps) {
  const [usernameInput, setUsernameInput] = useState(status?.username ?? "");
  const [authInput, setAuthInput] = useState("");
  const [busyMode, setBusyMode] = useState<string | null>(null);
  const [feedback, setFeedback] = useState<string | null>(null);

  useEffect(() => {
    if (open && status?.username) {
      setUsernameInput(status.username);
    }
  }, [open, status?.username]);

  if (!open) return null;

  const runSync = async (label: string, options: SyncOptions) => {
    setBusyMode(label);
    setFeedback(null);
    try {
      await onTriggerSync({
        ...options,
        username: usernameInput.trim() || undefined,
        authInput: authInput.trim() || undefined,
      });
      setFeedback(`${label} completed.`);
    } catch (err) {
      setFeedback(err instanceof Error ? err.message : "Sync failed");
    } finally {
      setBusyMode(null);
    }
  };

  return (
    <div
      className="fixed inset-0 z-50 flex items-center justify-center bg-black/70 backdrop-blur-[2px] p-4"
      onClick={onClose}
    >
      <div
        className="w-full max-w-lg rounded-[4px] border border-zinc-700/90 bg-[#111114] shadow-2xl overflow-hidden"
        onClick={(e) => e.stopPropagation()}
      >
        <div className="flex items-center justify-between h-9 px-3 border-b border-zinc-800 bg-[#141418]">
          <div className="flex items-center gap-1.5 text-[12px] font-semibold text-zinc-200">
            <Database className="h-3.5 w-3.5 text-indigo-400" />
            <span>Sync &amp; Local Store</span>
            {status && (
              <span className="ml-1 px-1.5 py-0.5 rounded-[2px] text-[10px] font-mono uppercase bg-zinc-800 text-zinc-300">
                {status.source}
              </span>
            )}
          </div>
          <button
            type="button"
            onClick={onClose}
            className="p-1 rounded text-zinc-400 hover:text-zinc-100 hover:bg-zinc-800 cursor-pointer"
          >
            <X className="h-3.5 w-3.5" />
          </button>
        </div>

        <div className="p-3 space-y-3">
          {/* Compact tabular sync stats */}
          <div className="grid grid-cols-4 divide-x divide-zinc-800 rounded-[3px] border border-zinc-800 bg-zinc-950/70">
            <div className="px-2.5 py-1.5">
              <div className="text-[10px] uppercase tracking-wider text-zinc-500">Submissions</div>
              <div className="font-mono tabular-nums text-[13px] font-semibold text-zinc-100">
                {status?.totalSubmissions ?? "—"}
              </div>
            </div>
            <div className="px-2.5 py-1.5">
              <div className="text-[10px] uppercase tracking-wider text-zinc-500">Unique Solved</div>
              <div className="font-mono tabular-nums text-[13px] font-semibold text-emerald-400">
                {status?.uniqueSolved ?? "—"}
              </div>
            </div>
            <div className="px-2.5 py-1.5">
              <div className="text-[10px] uppercase tracking-wider text-zinc-500">Catalog</div>
              <div className="font-mono tabular-nums text-[13px] font-semibold text-zinc-100">
                {status?.catalogCount ?? "—"}
              </div>
            </div>
            <div className="px-2.5 py-1.5">
              <div className="text-[10px] uppercase tracking-wider text-zinc-500">Last Sync</div>
              <div className="font-mono tabular-nums text-[11px] font-medium text-zinc-300 truncate">
                {status?.lastSyncedAt
                  ? new Date(status.lastSyncedAt).toLocaleTimeString([], {
                      hour: "2-digit",
                      minute: "2-digit",
                    })
                  : "Never"}
              </div>
            </div>
          </div>

          {/* Username input */}
          <div className="space-y-1">
            <label
              htmlFor="nc-username-input"
              className="flex items-center justify-between text-[11px] font-medium text-zinc-300"
            >
              <span>LeetCode Username</span>
              <span className="text-[10px] text-zinc-500 font-mono">stored in local SQLite</span>
            </label>
            <input
              id="nc-username-input"
              type="text"
              value={usernameInput}
              onChange={(e) => setUsernameInput(e.target.value)}
              placeholder="e.g. sqrtnegativ1"
              className="w-full h-7 rounded-[3px] border border-zinc-800 bg-zinc-950 px-2.5 font-mono text-[11px] text-zinc-200 placeholder:text-zinc-600 focus:border-indigo-500 focus:outline-none"
            />
          </div>

          {/* Auth paste box */}
          <div className="space-y-1">
            <label
              htmlFor="nc-auth-input"
              className="flex items-center justify-between text-[11px] font-medium text-zinc-300"
            >
              <span>LeetCode Auth (optional)</span>
              <span className="text-[10px] text-zinc-500 font-mono">
                LEETCODE_SESSION · Cookie header · Copy as cURL
              </span>
            </label>
            <textarea
              id="nc-auth-input"
              rows={3}
              value={authInput}
              onChange={(e) => setAuthInput(e.target.value)}
              placeholder="Paste LEETCODE_SESSION cookie value, raw Cookie header, or full 'Copy as cURL' from leetcode.com..."
              className="w-full rounded-[3px] border border-zinc-800 bg-zinc-950 px-2.5 py-1.5 font-mono text-[11px] text-zinc-200 placeholder:text-zinc-600 focus:border-indigo-500 focus:outline-none resize-none"
            />
          </div>

          {/* Action buttons */}
          <div className="flex flex-wrap items-center gap-1.5">
            <button
              type="button"
              disabled={busyMode !== null}
              onClick={() => runSync("Incremental Sync", { full: false, catalogOnly: false })}
              className="h-7 px-2.5 rounded-[3px] bg-indigo-600 hover:bg-indigo-500 disabled:opacity-50 text-[11px] font-medium text-white flex items-center gap-1.5 cursor-pointer"
            >
              <RefreshCw className={`h-3 w-3 ${busyMode === "Incremental Sync" ? "animate-spin" : ""}`} />
              Incremental Sync
            </button>
            <button
              type="button"
              disabled={busyMode !== null}
              onClick={() => runSync("Full Resync", { full: true, catalogOnly: false })}
              className="h-7 px-2.5 rounded-[3px] border border-zinc-700 bg-zinc-900 hover:bg-zinc-800 disabled:opacity-50 text-[11px] font-medium text-zinc-200 cursor-pointer"
            >
              Full Resync
            </button>
            <button
              type="button"
              disabled={busyMode !== null}
              onClick={() => runSync("Catalog Only", { full: false, catalogOnly: true })}
              className="h-7 px-2.5 rounded-[3px] border border-zinc-800 bg-zinc-950 hover:bg-zinc-800 disabled:opacity-50 text-[11px] font-medium text-zinc-300 cursor-pointer"
            >
              Catalog Only
            </button>
          </div>

          {(feedback || status?.message) && (
            <div className="rounded-[3px] border border-zinc-800 bg-zinc-950/80 px-2.5 py-1.5 text-[11px] font-mono text-zinc-400">
              {feedback ?? status?.message}
            </div>
          )}
        </div>
      </div>
    </div>
  );
}
