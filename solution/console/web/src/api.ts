// Every call goes to the console server itself (same origin): /chat, /feedback, /metrics, /personas.

export interface Persona {
  id: string;
  label: string;
  role: string;
  employee_id: number;
}

export interface Source {
  source_id: string;
  locator: string;
  snippet: string;
}

export interface ChatAnswer {
  answer: string;
  refused: boolean;
  needs_clarification: boolean;
  sql: string | null;
  sql_result: { columns: string[]; rows: unknown[][] } | null;
  sources: Source[];
  rewritten_question: string;
  message_id: string;
  route: string;
}

export interface Tag {
  text: string;
  kind: 'success' | 'warning' | 'error' | 'info' | 'neutral';
}

export interface Tile {
  label: string;
  value: string;
  target?: string;
  status?: Tag;
  arrow?: 'up' | 'down';
  delta?: string;
  trend?: 'up_good' | 'up_bad' | 'neutral';
  help?: string;
}

export interface ChartRow {
  group: string;
  key: string;
  value: number | null;
}

export interface Chart {
  id: string;
  title: string;
  kind: 'bars' | 'time_bars' | 'time_line' | 'grouped_bars' | 'combo';
  unit?: string;
  data: ChartRow[];
  alt: string;
  caption?: string;
}

export interface TableData {
  id: string;
  title: string;
  columns: { key: string; header: string }[];
  rows: Record<string, unknown>[];
  caption?: string;
}

export type StageId =
  | 'normalize'
  | 'input_guard'
  | 'understanding'
  | 'router'
  | 'nl2sql'
  | 'rag'
  | 'other'
  | 'database'
  | 'documents'
  | 'output_guard'
  | 'answer';

export interface StageStats {
  count: number;
  p50: number | null;
  p95: number | null;
}

export interface JourneyStep {
  node: StageId;
  ms: number | null;
  decision: string;
}

export interface Journey {
  time: string | null;
  role: string;
  question: string;
  route: string;
  outcome: string;
  total_ms: number | null;
  steps: JourneyStep[];
}

export interface Diagram {
  stages: Partial<Record<StageId, StageStats>>;
  journeys: Journey[];
}

export interface MetricsPage {
  diagram?: Diagram;
  empty: boolean;
  message?: string;
  error?: string;
  headline?: string;
  tags: Tag[];
  tiles: Tile[];
  charts: Chart[];
  tables: TableData[];
  details?: { tags: Tag[]; tiles: Tile[]; charts: Chart[]; tables: TableData[] } | null;
}

async function call<T>(path: string, init?: RequestInit): Promise<T> {
  const response = await fetch(path, { ...init, headers: { 'Content-Type': 'application/json', ...(init?.headers ?? {}) } });
  if (!response.ok) {
    let detail = `${response.status}`;
    try {
      const body = await response.json();
      if (typeof body?.detail === 'string') detail = body.detail;
      else if (typeof body?.error === 'string') detail = body.error;
    } catch {
      /* not JSON */
    }
    throw new Error(detail);
  }
  return (await response.json()) as T;
}

export const getPersonas = () => call<Persona[]>('/personas');

export const sendChat = (persona: string, sessionId: string, message: string) =>
  call<ChatAnswer>('/chat', { method: 'POST', body: JSON.stringify({ persona, session_id: sessionId, message }) });

export const sendFeedback = (persona: string, sessionId: string, messageId: string, rating: number | null, correction: string | null) =>
  call<{ ok: boolean }>('/feedback', {
    method: 'POST',
    body: JSON.stringify({ persona, session_id: sessionId, message_id: messageId, rating, correction }),
  });

export async function getMetrics(page: string, period: string, since?: string | null): Promise<MetricsPage> {
  const query = `period=${encodeURIComponent(period)}${since ? `&since=${encodeURIComponent(since)}` : ''}`;
  const response = await fetch(`/metrics/${encodeURIComponent(page)}?${query}`);
  const body = (await response.json()) as MetricsPage;
  if (!response.ok && !body.error) throw new Error(`${response.status}`);
  return body;
}

export function newSessionId(): string {
  const bytes = new Uint8Array(12);
  crypto.getRandomValues(bytes);
  return 'console-' + Array.from(bytes, (b) => b.toString(16).padStart(2, '0')).join('');
}
