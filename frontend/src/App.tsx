import {
  Archive,
  BookOpen,
  Brain,
  CheckCircle2,
  ChevronRight,
  Database,
  History,
  Loader2,
  MessageSquareText,
  PenLine,
  Play,
  Plus,
  RefreshCw,
  RotateCcw,
  Save,
  Send,
  Sparkles,
  Trash2,
  X
} from "lucide-react";
import { useEffect, useMemo, useState } from "react";
import {
  advanceThread,
  archiveMemory,
  archiveThread,
  deleteThread,
  getHealth,
  getThread,
  listMemories,
  listThreads,
  renameThread,
  restoreThread,
  startThread,
  submitAnswerStream,
  updateMemory
} from "./api";
import type { AgentState, MemoryRecord, ThreadRecord, ToolEvent } from "./types";

const SAMPLE_MATERIAL =
  "Anemia affects red blood cells, hemoglobin, and oxygen transport. Low hemoglobin means less oxygen reaches tissues, which can cause fatigue and weakness.";

function currentCheckpoint(state: AgentState | null) {
  if (!state?.checkpoints?.length) return null;
  const index = state.current_checkpoint_index || 0;
  return state.checkpoints[index] || null;
}

function scoreLabel(value?: number) {
  if (typeof value !== "number") return "--";
  return `${Math.round(value * 100)}%`;
}

export function App() {
  const [health, setHealth] = useState<Record<string, unknown>>({});
  const [threads, setThreads] = useState<ThreadRecord[]>([]);
  const [memories, setMemories] = useState<MemoryRecord[]>([]);
  const [activeThread, setActiveThread] = useState<ThreadRecord | null>(null);
  const [state, setState] = useState<AgentState | null>(null);
  const [streamEvents, setStreamEvents] = useState<ToolEvent[]>([]);
  const [title, setTitle] = useState("Anemia teach-back");
  const [topicInput, setTopicInput] = useState("");
  const [selectedTopics, setSelectedTopics] = useState<string[]>(["Anemia"]);
  const [learningGoal, setLearningGoal] = useState("Explain anemia in simple physiological terms.");
  const [material, setMaterial] = useState(SAMPLE_MATERIAL);
  const [maxCheckpoints, setMaxCheckpoints] = useState(3);
  const [answer, setAnswer] = useState("");
  const [renaming, setRenaming] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");

  const checkpoint = currentCheckpoint(state);
  const existingTopics = useMemo(() => {
    const topics = new Set<string>();
    for (const thread of threads) {
      const labels = thread.topic_labels?.length ? thread.topic_labels : thread.topic.split(",");
      labels.map((item) => item.trim()).filter(Boolean).forEach((item) => topics.add(item));
    }
    return [...topics].sort((a, b) => a.localeCompare(b));
  }, [threads]);
  const topicSuggestions = useMemo(() => {
    const selected = new Set(selectedTopics.map((item) => item.toLowerCase()));
    return existingTopics.filter((item) => !selected.has(item.toLowerCase()));
  }, [existingTopics, selectedTopics]);
  const events = useMemo(() => {
    const fromState = state?.tool_events || [];
    return [...fromState, ...streamEvents].slice(-12);
  }, [state, streamEvents]);

  async function refreshAll() {
    const [healthData, threadData, memoryData] = await Promise.all([getHealth(), listThreads(true), listMemories(true)]);
    setHealth(healthData);
    setThreads(threadData);
    setMemories(memoryData);
  }

  useEffect(() => {
    refreshAll().catch((exc) => setError(String(exc)));
  }, []);

  async function createThread() {
    setBusy(true);
    setError("");
    try {
      const labels = addTopicsFromText(topicInput, selectedTopics);
      setSelectedTopics(labels);
      setTopicInput("");
      const response = await startThread({
        title,
        topic: labels.join(", "),
        topic_labels: labels,
        learning_goal: learningGoal,
        material,
        max_checkpoints: maxCheckpoints
      });
      setActiveThread(response.thread);
      setState(response.state);
      setAnswer("");
      setStreamEvents([]);
      await refreshAll();
    } catch (exc) {
      setError(String(exc));
    } finally {
      setBusy(false);
    }
  }

  function addTopic(topic: string) {
    const normalized = topic.trim();
    if (!normalized) return;
    setSelectedTopics((prev) => (prev.some((item) => item.toLowerCase() === normalized.toLowerCase()) ? prev : [...prev, normalized]));
    setTopicInput("");
  }

  function removeTopic(topic: string) {
    setSelectedTopics((prev) => prev.filter((item) => item !== topic));
  }

  function commitTopicInput() {
    setSelectedTopics((prev) => addTopicsFromText(topicInput, prev));
    setTopicInput("");
  }

  async function selectThread(thread: ThreadRecord) {
    setBusy(true);
    setError("");
    try {
      const response = await getThread(thread.id);
      setActiveThread(response.thread);
      setRenaming(response.thread.title);
      setState(response.state);
      setStreamEvents([]);
    } catch (exc) {
      setError(String(exc));
    } finally {
      setBusy(false);
    }
  }

  async function submitAnswer() {
    if (!activeThread) return;
    setBusy(true);
    setError("");
    setStreamEvents([]);
    try {
      await submitAnswerStream(activeThread.id, answer, (update) => {
        const node = Object.keys(update).find((key) => key !== "done" && key !== "state");
        if (!node) return;
        setStreamEvents((prev) => [
          ...prev,
          {
            name: node,
            status: "succeeded",
            summary: "Stream update received.",
            payload: update[node] as Record<string, unknown>,
            created_at: new Date().toISOString()
          }
        ]);
      });
      const response = await getThread(activeThread.id);
      setActiveThread(response.thread);
      setState(response.state);
      setAnswer("");
      const memoryData = await listMemories(true);
      setMemories(memoryData);
      await refreshAll();
    } catch (exc) {
      setError(String(exc));
    } finally {
      setBusy(false);
    }
  }

  async function advance() {
    if (!activeThread) return;
    setBusy(true);
    setError("");
    try {
      const response = await advanceThread(activeThread.id);
      setActiveThread(response.thread);
      setState(response.state);
      setAnswer("");
      await refreshAll();
    } catch (exc) {
      setError(String(exc));
    } finally {
      setBusy(false);
    }
  }

  async function saveRename() {
    if (!activeThread || !renaming.trim()) return;
    const response = await renameThread(activeThread.id, renaming);
    setActiveThread(response.thread);
    await refreshAll();
  }

  async function toggleArchive(thread: ThreadRecord) {
    if (thread.status === "archived") {
      await restoreThread(thread.id);
    } else {
      await archiveThread(thread.id);
    }
    await refreshAll();
  }

  async function removeThread(thread: ThreadRecord) {
    const confirmed = window.confirm(`Delete thread "${thread.title}"? This removes its thread metadata and saved graph state.`);
    if (!confirmed) return;
    await deleteThread(thread.id);
    if (activeThread?.id === thread.id) {
      setActiveThread(null);
      setState(null);
      setStreamEvents([]);
    }
    await refreshAll();
  }

  async function saveMemory(memory: MemoryRecord, text: string) {
    await updateMemory({ ...memory, text });
    setMemories(await listMemories(true));
  }

  async function hideMemory(memoryId: string) {
    await archiveMemory(memoryId);
    setMemories(await listMemories(true));
  }

  return (
    <div className="shell">
      <aside className="sidebar">
        <div className="brand">
          <div className="brandMark">
            <Sparkles size={18} />
          </div>
          <div>
            <h1>Chiron</h1>
            <p>{String(health.persistence || "memory")} persistence</p>
          </div>
        </div>

        <section className="panel">
          <div className="panelHeader">
            <BookOpen size={16} />
            <span>Checkpoint Generator</span>
          </div>
          <label className="fieldLabel" htmlFor="thread-title">
            Thread name
          </label>
          <input id="thread-title" value={title} onChange={(event) => setTitle(event.target.value)} placeholder="Title" />
          <label className="fieldLabel" htmlFor="learning-topic">
            Learning topics
          </label>
          <div className="topicInputRow">
            <input
              id="learning-topic"
              value={topicInput}
              onChange={(event) => setTopicInput(event.target.value)}
              onKeyDown={(event) => {
                if (event.key === "Enter" || event.key === ",") {
                  event.preventDefault();
                  commitTopicInput();
                }
              }}
              placeholder="Type a topic, press Enter"
            />
            <button className="iconButton" onClick={commitTopicInput} title="Add topic">
              <Plus size={16} />
            </button>
          </div>
          <div className="topicChipGroup">
            {selectedTopics.map((item) => (
              <button className="topicChip selected" key={item} onClick={() => removeTopic(item)} title="Remove topic">
                {item}
                <X size={13} />
              </button>
            ))}
          </div>
          {topicSuggestions.length > 0 && (
            <div className="topicSuggestions">
              {topicSuggestions.map((item) => (
                <button className="topicChip" key={item} onClick={() => addTopic(item)}>
                  {item}
                </button>
              ))}
            </div>
          )}
          <label className="fieldLabel" htmlFor="learning-goal">
            Learning goal
          </label>
          <textarea
            id="learning-goal"
            value={learningGoal}
            onChange={(event) => setLearningGoal(event.target.value)}
            rows={3}
            placeholder="What do you want the checkpoints to emphasize?"
          />
          <label className="fieldLabel" htmlFor="source-material">
            Source material / description
          </label>
          <textarea id="source-material" value={material} onChange={(event) => setMaterial(event.target.value)} rows={6} />
          <div className="inlineControl">
            <label>Checkpoints</label>
            <input
              type="number"
              min={1}
              max={12}
              value={maxCheckpoints}
              onChange={(event) => setMaxCheckpoints(Number(event.target.value))}
            />
          </div>
          <button className="primary" onClick={createThread} disabled={busy}>
            {busy ? <Loader2 className="spin" size={16} /> : <Play size={16} />}
            Start
          </button>
        </section>

        <section className="threadList">
          <div className="panelHeader">
            <History size={16} />
            <span>Threads</span>
          </div>
          {threads.map((thread) => (
            <div
              key={thread.id}
              className={`threadItem ${activeThread?.id === thread.id ? "active" : ""}`}
              onClick={() => selectThread(thread)}
              role="button"
              tabIndex={0}
            >
              <span>
                <strong>{thread.title}</strong>
                <small>{(thread.topic_labels?.length ? thread.topic_labels.join(", ") : thread.topic) || "Untitled"} - {thread.status}</small>
              </span>
              <button
                className="iconButton"
                onClick={(event) => {
                  event.stopPropagation();
                  toggleArchive(thread);
                }}
                title={thread.status === "archived" ? "Restore" : "Archive"}
              >
                {thread.status === "archived" ? <RotateCcw size={15} /> : <Archive size={15} />}
              </button>
              <button
                className="iconButton danger"
                onClick={(event) => {
                  event.stopPropagation();
                  removeThread(thread);
                }}
                title="Delete thread"
              >
                <Trash2 size={15} />
              </button>
            </div>
          ))}
        </section>
      </aside>

      <main className="workspace">
        <header className="topbar">
          <div>
            <p className="eyebrow">Teach-back workspace</p>
            <h2>{activeThread?.title || "No active thread"}</h2>
          </div>
          {activeThread && (
            <div className="renameGroup">
              <input value={renaming || activeThread.title} onChange={(event) => setRenaming(event.target.value)} />
              <button className="iconButton strong" onClick={saveRename} title="Save title">
                <Save size={16} />
              </button>
            </div>
          )}
        </header>

        {error && <div className="errorLine">{error}</div>}

        <section className="checkpointSurface">
          {checkpoint ? (
            <>
              <div className="checkpointHeader">
                <div>
                  <p className="eyebrow">
                    Checkpoint {(state?.current_checkpoint_index || 0) + 1} / {state?.checkpoints?.length || 0}
                  </p>
                  <h3>{checkpoint.concept}</h3>
                </div>
                <div className={`statusPill ${state?.verification?.passed ? "passed" : "review"}`}>
                  {state?.verification?.passed ? <CheckCircle2 size={15} /> : <MessageSquareText size={15} />}
                  {state?.verification ? scoreLabel(state.verification.mastery_score) : "ready"}
                </div>
              </div>

              <p className="question">{checkpoint.teach_back_question}</p>

              <div className="criteriaGrid">
                <div>
                  <h4>Pass Criteria</h4>
                  {checkpoint.pass_criteria.map((item) => (
                    <p key={item}>{item}</p>
                  ))}
                </div>
                <div>
                  <h4>Sub-checkpoints</h4>
                  {checkpoint.sub_checkpoints.map((item) => (
                    <p key={item}>{item}</p>
                  ))}
                </div>
              </div>

              <textarea
                className="answerBox"
                value={answer}
                onChange={(event) => setAnswer(event.target.value)}
                rows={7}
                placeholder="Write the teach-back answer..."
              />

              <div className="actionRow">
                <button className="primary" onClick={submitAnswer} disabled={busy || !answer.trim()}>
                  {busy ? <Loader2 className="spin" size={16} /> : <Send size={16} />}
                  Submit
                </button>
                <button onClick={advance} disabled={busy || !activeThread}>
                  <ChevronRight size={16} />
                  Next
                </button>
              </div>

              {state?.verification && (
                <div className="feedbackBand">
                  <strong>{state.verification.passed ? "Passed" : "Needs review"}</strong>
                  <span>{state.verification.feedback}</span>
                </div>
              )}
            </>
          ) : (
            <div className="emptyState">
              <Brain size={34} />
              <h3>Start or select a thread</h3>
              <p>Chiron will generate checkpoints, verify teach-back answers, and persist memory by thread.</p>
            </div>
          )}
        </section>
      </main>

      <aside className="inspector">
        <section className="panel">
          <div className="panelHeader">
            <PenLine size={16} />
            <span>Planner</span>
          </div>
          <p className="muted">{state?.planner_output?.goal || "Waiting for graph activity."}</p>
          {(state?.planner_output?.steps || []).map((step) => (
            <div className="listLine" key={step}>
              <CheckCircle2 size={14} />
              <span>{step}</span>
            </div>
          ))}
        </section>

        <section className="panel">
          <div className="panelHeader">
            <RefreshCw size={16} />
            <span>Execution</span>
          </div>
          <div className="eventList">
            {events.map((event, index) => (
              <div className="eventItem" key={`${event.name}-${index}`}>
                <span className={`dot ${event.status}`} />
                <div>
                  <strong>{event.name}</strong>
                  <small>{event.summary}</small>
                </div>
              </div>
            ))}
          </div>
        </section>

        <section className="panel memoryPanel">
          <div className="panelHeader">
            <Database size={16} />
            <span>Memory</span>
          </div>
          {memories.map((memory) => (
            <MemoryEditor key={memory.id} memory={memory} onSave={saveMemory} onArchive={hideMemory} />
          ))}
        </section>

        <section className="panel">
          <div className="panelHeader">
            <Brain size={16} />
            <span>Verifier</span>
          </div>
          <p className="metric">{scoreLabel(state?.verification?.mastery_score)}</p>
          <p className="muted">{state?.verification?.misconception_type || "none"}</p>
        </section>
      </aside>
    </div>
  );
}

function addTopicsFromText(text: string, current: string[]) {
  const next = [...current];
  for (const raw of text.split(/[,，\n]/)) {
    const normalized = raw.trim();
    if (!normalized) continue;
    if (!next.some((item) => item.toLowerCase() === normalized.toLowerCase())) {
      next.push(normalized);
    }
  }
  return next;
}

function MemoryEditor({
  memory,
  onSave,
  onArchive
}: {
  memory: MemoryRecord;
  onSave: (memory: MemoryRecord, text: string) => Promise<void>;
  onArchive: (memoryId: string) => Promise<void>;
}) {
  const [text, setText] = useState(memory.text);

  useEffect(() => {
    setText(memory.text);
  }, [memory.text]);

  return (
    <div className={`memoryItem ${memory.archived ? "archived" : ""}`}>
      <div className="memoryMeta">
        <span>{memory.kind}</span>
        <small>{Math.round(memory.confidence * 100)}%</small>
      </div>
      <textarea value={text} onChange={(event) => setText(event.target.value)} rows={3} />
      <div className="actionRow compact">
        <button onClick={() => onSave(memory, text)}>
          <Save size={14} />
          Save
        </button>
        {!memory.archived && (
          <button onClick={() => onArchive(memory.id)}>
            <Archive size={14} />
            Archive
          </button>
        )}
      </div>
    </div>
  );
}
