export type Status = "active" | "archived" | "completed";

export interface LearningCheckpoint {
  concept: string;
  teach_back_question: string;
  pass_criteria: string[];
  sub_checkpoints: string[];
  todos: string[];
  common_misconceptions: string[];
}

export interface LearningVerification {
  passed: boolean;
  mastery_score: number;
  missing_key_points: string[];
  misconception_detected: boolean;
  misconception_type: string;
  feedback: string;
}

export interface ReflectionOutput {
  root_cause: string;
  feedback: string;
  sub_checkpoints: string[];
  todos: string[];
}

export interface PlannerOutput {
  action: string;
  goal: string;
  steps: string[];
  tool_names: string[];
  success_criteria: string[];
}

export interface ToolEvent {
  name: string;
  status: "pending" | "running" | "succeeded" | "failed";
  summary: string;
  payload: Record<string, unknown>;
  created_at: string;
}

export interface MemoryRecord {
  id: string;
  user_id: string;
  kind: string;
  text: string;
  confidence: number;
  evidence: string[];
  source_thread_ids: string[];
  source_checkpoint_ids: string[];
  created_at: string;
  updated_at: string;
  archived: boolean;
}

export interface MemoryUpdate {
  operation: string;
  target_id?: string | null;
  draft?: MemoryRecord | null;
  rationale: string;
  committed: boolean;
}

export interface ThreadRecord {
  id: string;
  user_id: string;
  title: string;
  topic: string;
  topic_labels: string[];
  learning_goal: string;
  status: Status;
  current_checkpoint_index: number;
  checkpoint_count: number;
  created_at: string;
  updated_at: string;
}

export interface AgentState {
  action?: string;
  user_id?: string;
  thread_id?: string;
  session_title?: string;
  session_status?: string;
  topic?: string;
  topic_labels?: string[];
  learning_goal?: string;
  material?: string;
  source?: string;
  max_checkpoints?: number;
  checkpoints?: LearningCheckpoint[];
  notion_page_ids?: string[];
  current_checkpoint_index?: number;
  current_answer?: string;
  verification?: LearningVerification | null;
  reflection?: ReflectionOutput | null;
  planner_output?: PlannerOutput | null;
  tool_events?: ToolEvent[];
  memory_context?: MemoryRecord[];
  memory_updates?: MemoryUpdate[];
  committed_memory_ids?: string[];
  notion_sync?: Record<string, unknown>;
  attempt_counts?: Record<string, number>;
  logs?: Array<Record<string, unknown>>;
}

export interface ThreadResponse {
  thread: ThreadRecord;
  state: AgentState;
}
