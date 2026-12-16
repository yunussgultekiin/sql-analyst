import type { components } from "./api-types";

type Schemas = components["schemas"];

export type Connection = Schemas["ConnectionResponse"];
type ConnectionCreate = Schemas["ConnectionCreate"];
type ConnectionUpdate = Schemas["ConnectionUpdate"];
export type ConnectionTestRequest = Schemas["ConnectionTestRequest"];
export type ConnectionTest = Schemas["ConnectionTestResponse"];
export type ErrorCode = NonNullable<ConnectionTest["error_code"]>;
export type DatabaseType = Schemas["DatabaseTypeResponse"];
export type Catalog = Schemas["Catalog"];
export type CatalogTable = Schemas["CatalogTable"];
export type ErDiagram = Schemas["ErDiagram"];
export type ErNode = Schemas["ErNode"];
export type ErEdge = Schemas["ErEdge"];
export type QueryRequest = Schemas["QueryRequest"];
export type Language = QueryRequest["language"];
export type QueryRun = Schemas["QueryRunResponse"];
export type Analysis = Schemas["AnalysisResult"];
export type HistoryPage = Schemas["HistoryPage"];
export type HistoryItem = Schemas["HistoryItem"];
export type HistoryDetail = Schemas["HistoryDetail"];
export type Nl2SqlRequest = Schemas["Nl2SqlRequest"];
export type AgentStatus = Schemas["AgentStatusResponse"];
export type AgentUsage = Schemas["AgentUsage"];
type IndexResult = Schemas["IndexResponse"];
export type SemanticOverview = Schemas["SemanticOverview"];
type SaveExampleResult = Schemas["SaveExampleResponse"];

const API_BASE = "/api";
const JSON_HEADERS = { "Content-Type": "application/json" };
const NO_CONTENT = 204;

export class ApiError extends Error {
  constructor(message: string, readonly status: number, readonly code: ErrorCode | null = null) {
    super(message);
  }
}

type ValidationDetail = { msg: string }[];

function detailMessage(detail: unknown, fallback: string): string {
  if (typeof detail === "string") return detail;
  if (Array.isArray(detail)) return (detail as ValidationDetail).map((item) => item.msg).join("; ");
  return fallback;
}

async function readError(response: Response): Promise<ApiError> {
  const fallback = `Request failed (${response.status})`;
  try {
    const body = (await response.json()) as {
      detail?: unknown;
      error_code?: ErrorCode;
    };
    return new ApiError(detailMessage(body.detail, fallback), response.status, body.error_code);
  } catch {
    return new ApiError(fallback, response.status);
  }
}

async function request<T>(path: string, init: RequestInit = {}): Promise<T> {
  const response = await fetch(`${API_BASE}${path}`, { ...init, headers: { ...JSON_HEADERS, ...init.headers } });
  if (!response.ok) throw await readError(response);
  if (response.status === NO_CONTENT) return undefined as T;
  return (await response.json()) as T;
}

async function openStream(path: string, body: unknown, signal: AbortSignal): Promise<ReadableStream<Uint8Array>> {
  const init = { method: "POST", headers: JSON_HEADERS, body: JSON.stringify(body), signal };
  const response = await fetch(`${API_BASE}${path}`, init);
  if (!response.ok) throw await readError(response);
  if (!response.body) throw new ApiError(`Request failed (${response.status})`, response.status);
  return response.body;
}

function post<T>(path: string, body?: unknown, signal?: AbortSignal): Promise<T> {
  return request<T>(path, { method: "POST", signal, body: body === undefined ? undefined : JSON.stringify(body) });
}

export const api = {
  databaseTypes: () => request<DatabaseType[]>("/database-types"),
  connections: () => request<Connection[]>("/connections"),
  createConnection: (body: ConnectionCreate) => post<Connection>("/connections", body),
  updateConnection: (id: number, body: ConnectionUpdate) =>
    request<Connection>(`/connections/${id}`, { method: "PATCH", body: JSON.stringify(body) }),
  deleteConnection: (id: number) => request<void>(`/connections/${id}`, { method: "DELETE" }),
  testConnection: (body: ConnectionTestRequest) => post<ConnectionTest>("/connections/test", body),
  indexConnection: (id: number) => post<IndexResult>(`/connections/${id}/index`),
  schema: (id: number) => request<Catalog>(`/connections/${id}/schema`),
  semantic: (id: number) => request<SemanticOverview>(`/connections/${id}/semantic`),
  er: (id: number) => request<ErDiagram>(`/connections/${id}/er`),
  runQuery: (body: QueryRequest, signal: AbortSignal) => post<QueryRun>("/queries/run", body, signal),
  history: (connectionId: number, limit: number, offset: number) =>
    request<HistoryPage>(`/history?connection_id=${connectionId}&limit=${limit}&offset=${offset}`),
  historyDetail: (id: number) => request<HistoryDetail>(`/history/${id}`),
  saveExample: (id: number, question: string | null) =>
    post<SaveExampleResult>(`/history/${id}/save-example`, { question }),
  nl2sql: (body: Nl2SqlRequest, signal: AbortSignal) => openStream("/nl2sql", body, signal),
  agentStatus: () => request<AgentStatus>("/agent/status")
};
