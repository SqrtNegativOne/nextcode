import type {
  PatternState,
  ProblemCandidate,
  ProblemNote,
  QueueFilters,
  ReviewGrade,
  SyncOptions,
  SyncStatus,
  UserConfig,
} from "../types/domain";
import type { EngineAdapter } from "./engineAdapter";

const DEFAULT_API_BASE = "http://127.0.0.1:8765/api";

function resolveApiBase(): string {
  const envUrl = import.meta.env.VITE_API_URL as string | undefined;
  return (envUrl && envUrl.trim().length > 0 ? envUrl.trim() : DEFAULT_API_BASE).replace(/\/+$/, "");
}

/**
 * Clean REST client targeting local FastAPI (or any compatible HTTP engine).
 * Sends UserConfig & QueueFilters explicitly so the server stays stateless wrt UI sliders.
 */
export class HttpEngineAdapter implements EngineAdapter {
  readonly source = "api" as const;
  readonly label = "FastAPI";
  private readonly baseUrl: string;

  constructor(baseUrl?: string) {
    this.baseUrl = (baseUrl ?? resolveApiBase()).replace(/\/+$/, "");
  }

  private async request<T>(path: string, init?: RequestInit): Promise<T> {
    const res = await fetch(`${this.baseUrl}${path}`, {
      headers: {
        "Content-Type": "application/json",
        ...(init?.headers ?? {}),
      },
      ...init,
    });

    if (!res.ok) {
      const detail = await res.text().catch(() => "");
      throw new Error(`API ${res.status} ${res.statusText}${detail ? `: ${detail.slice(0, 160)}` : ""}`);
    }

    if (res.status === 204) {
      return undefined as T;
    }

    return (await res.json()) as T;
  }

  async getQueue(config: UserConfig, filters: QueueFilters): Promise<ProblemCandidate[]> {
    return this.request<ProblemCandidate[]>("/queue", {
      method: "POST",
      body: JSON.stringify({ config, filters }),
    });
  }

  async getPatterns(config: UserConfig): Promise<PatternState[]> {
    return this.request<PatternState[]>("/patterns", {
      method: "POST",
      body: JSON.stringify({ config }),
    });
  }

  async getSyncStatus(): Promise<SyncStatus> {
    const status = await this.request<SyncStatus>("/sync/status", { method: "GET" });
    return { ...status, source: "api" };
  }

  async submitReview(slug: string, grade: ReviewGrade, note?: ProblemNote): Promise<void> {
    await this.request<void>(`/problems/${encodeURIComponent(slug)}/review`, {
      method: "POST",
      body: JSON.stringify({ grade, note }),
    });
  }

  async togglePin(slug: string): Promise<void> {
    await this.request<void>(`/problems/${encodeURIComponent(slug)}/pin`, {
      method: "POST",
    });
  }

  async saveNote(slug: string, note: ProblemNote): Promise<void> {
    await this.request<void>(`/problems/${encodeURIComponent(slug)}/note`, {
      method: "PUT",
      body: JSON.stringify(note),
    });
  }

  async getNote(slug: string): Promise<ProblemNote | null> {
    try {
      return await this.request<ProblemNote | null>(`/problems/${encodeURIComponent(slug)}/note`, {
        method: "GET",
      });
    } catch {
      return null;
    }
  }

  async triggerSync(options: SyncOptions): Promise<SyncStatus> {
    const status = await this.request<SyncStatus>("/sync", {
      method: "POST",
      body: JSON.stringify(options),
    });
    return { ...status, source: "api" };
  }
}
