import type { AgentState, MemoryRecord, ThreadRecord, ThreadResponse } from "./types";

const API_BASE = import.meta.env.VITE_CHIRON_API_URL || "http://127.0.0.1:8000";

async function request<T>(path: string, init?: RequestInit): Promise<T> {
  const response = await fetch(`${API_BASE}${path}`, {
    headers: { "Content-Type": "application/json", ...(init?.headers || {}) },
    ...init
  });
  if (!response.ok) {
    const detail = await response.text();
    throw new Error(detail || `Request failed: ${response.status}`);
  }
  return (await response.json()) as T;
}

export function getHealth(): Promise<Record<string, unknown>> {
  return request("/api/health");
}

export async function listThreads(includeArchived = false): Promise<ThreadRecord[]> {
  const data = await request<{ threads: ThreadRecord[] }>(`/api/threads?include_archived=${includeArchived}`);
  return data.threads;
}

export function getThread(threadId: string): Promise<ThreadResponse> {
  return request(`/api/threads/${threadId}`);
}

export function startThread(input: {
  title: string;
  topic: string;
  topic_labels: string[];
  learning_goal: string;
  material: string;
  max_checkpoints: number;
}): Promise<ThreadResponse> {
  return request("/api/threads", {
    method: "POST",
    body: JSON.stringify(input)
  });
}

export function renameThread(threadId: string, title: string): Promise<{ thread: ThreadRecord }> {
  return request(`/api/threads/${threadId}`, {
    method: "PATCH",
    body: JSON.stringify({ title })
  });
}

export function archiveThread(threadId: string): Promise<{ thread: ThreadRecord }> {
  return request(`/api/threads/${threadId}/archive`, { method: "POST" });
}

export function restoreThread(threadId: string): Promise<{ thread: ThreadRecord }> {
  return request(`/api/threads/${threadId}/restore`, { method: "POST" });
}

export function deleteThread(threadId: string): Promise<{ deleted: boolean; id: string }> {
  return request(`/api/threads/${threadId}`, { method: "DELETE" });
}

export function advanceThread(threadId: string): Promise<ThreadResponse> {
  return request(`/api/threads/${threadId}/advance`, { method: "POST" });
}

export async function submitAnswerStream(
  threadId: string,
  answer: string,
  onUpdate: (update: Record<string, unknown>) => void
): Promise<ThreadResponse | null> {
  const response = await fetch(`${API_BASE}/api/threads/${threadId}/answer-stream`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ answer })
  });
  if (!response.ok || !response.body) {
    const detail = await response.text();
    throw new Error(detail || `Request failed: ${response.status}`);
  }

  const reader = response.body.getReader();
  const decoder = new TextDecoder();
  let buffer = "";
  let finalPayload: ThreadResponse | null = null;

  while (true) {
    const { done, value } = await reader.read();
    if (done) break;
    buffer += decoder.decode(value, { stream: true });
    const chunks = buffer.split("\n\n");
    buffer = chunks.pop() || "";
    for (const chunk of chunks) {
      const line = chunk.trim();
      if (!line.startsWith("data:")) continue;
      const payload = JSON.parse(line.slice(5).trim()) as Record<string, unknown>;
      onUpdate(payload);
      if (payload.done && payload.state) {
        finalPayload = {
          thread: { id: threadId } as ThreadRecord,
          state: payload.state as AgentState
        };
      }
    }
  }
  return finalPayload;
}

export async function listMemories(includeArchived = false): Promise<MemoryRecord[]> {
  const data = await request<{ memories: MemoryRecord[] }>(`/api/memories?include_archived=${includeArchived}`);
  return data.memories;
}

export function updateMemory(memory: MemoryRecord): Promise<{ memory: MemoryRecord }> {
  return request(`/api/memories/${memory.id}`, {
    method: "PATCH",
    body: JSON.stringify({
      kind: memory.kind,
      text: memory.text,
      confidence: memory.confidence,
      evidence: memory.evidence,
      archived: memory.archived
    })
  });
}

export function archiveMemory(memoryId: string): Promise<{ memory: MemoryRecord }> {
  return request(`/api/memories/${memoryId}/archive`, { method: "POST" });
}
