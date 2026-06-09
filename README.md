# Chiron Learning Agent

Chiron is a portfolio-grade LangGraph learning agent for Feynman-style
teach-back practice. It turns source material into checkpoints, verifies learner
answers, persists thread state and long-term memory, and writes learning records
to Notion.

Notion is intentionally a writer, not the source of truth. Thread state belongs
to the LangGraph checkpointer, long-term memory belongs to the LangGraph Store,
and Notion receives checkpoint pages, answer history, feedback, todos, and memory
summaries.

## Architecture

The main graph is exported as `chiron` in `langgraph.json`.

Core graph nodes:

- `planner`: creates a visible run plan for the frontend execution panel.
- `memory_retrieval`: searches long-term memory for the active user/thread.
- `generate_checkpoints`: creates teach-back checkpoints from study material.
- `answer_verifier`: scores the learner answer and detects misconceptions.
- `reflection`: creates targeted todos after failed attempts.
- `memory_update_proposer`: extracts durable memory updates from verification.
- `memory_commit`: writes memory records to the LangGraph Store.
- `notion_sync`: writes learning records to Notion or the dry-run writer.

Supported graph actions:

- `start_session`
- `submit_answer`
- `advance_checkpoint`
- `refresh_memory`

## Setup

Use the existing conda environment:

```powershell
conda activate langgraph_env
pip install -r requirements.txt
```

Install frontend dependencies:

```powershell
cd frontend
npm install
```

Create `.env` from `.env.example` and fill the values you want to use. For a
local mock demo, keep `CHIRON_MOCK_LLM=true` and `CHIRON_DISABLE_NOTION=true`.

## Run

Start the backend API:

```powershell
conda activate langgraph_env
python -m chiron.server
```

Start the frontend:

```powershell
cd frontend
npm run dev
```

Open:

- Backend health: http://127.0.0.1:8000/api/health
- Frontend workbench: http://127.0.0.1:5173

## LangGraph Studio

The graph entrypoint is configured in `langgraph.json`:

```json
{
  "graphs": {
    "chiron": "./src/chiron/graph.py:graph"
  }
}
```

After installing the LangGraph CLI, run from the project root:

```powershell
conda activate langgraph_env
langgraph dev
```

## Postgres Persistence

For the serious demo, configure PostgreSQL and set:

```env
CHIRON_DATABASE_URL=postgresql://chiron_app:chiron_dev_password@127.0.0.1:5432/chiron
```

Recommended local Windows layout:

- PostgreSQL version: 18.x
- Data directory: `D:\PostgreSQL\18\data`
- Database: `chiron`
- User: `chiron_app`

After installing PostgreSQL, initialize the local database:

```powershell
.\scripts\bootstrap_postgres_windows.ps1
```

For portable reproduction, a Docker Compose file is also included:

```powershell
docker compose up -d postgres
```

When `CHIRON_DATABASE_URL` is not set, Chiron uses LangGraph's in-memory
checkpointer/store so tests and mock demos still run.

## Notion Writer

Create a Notion database with these properties:

| Property | Type |
| --- | --- |
| Checkpoint or Name | Title |
| Topic | Select or Text |
| Status | Select or Status |
| Mastery Score | Number |
| Attempt Count | Number |
| Misconception | Checkbox |
| Missing Key Points | Text |
| Last Feedback | Text |
| Due Date | Date |
| Source | Text |

`Status` should include options compatible with `Not Started`, `Needs Review`,
and `Passed`.

Set:

```env
NOTION_API_KEY=secret_xxx
NOTION_CHECKPOINT_DB_ID=xxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxx
CHIRON_DISABLE_NOTION=false
```

## CLI Compatibility

The original CLI path still works for quick demos:

```powershell
conda activate langgraph_env
python -m chiron.cli --material materials/anemia.txt --topic "Anemia" --max-checkpoints 3 --mock-llm --dry-run
```

## Tests

```powershell
conda activate langgraph_env
pytest -q
```

Postgres integration tests run only when `CHIRON_DATABASE_URL` is configured.
