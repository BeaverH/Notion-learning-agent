"""Command-line demo for the Notion learning agent."""

from __future__ import annotations

import argparse
from pathlib import Path

from .agent import ChironAgent
from .config import Settings
from .notion_store import InMemoryLearningStore, NotionError, NotionLearningStore


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Run the Chiron Notion learning agent MVP.")
    parser.add_argument("--material", help="Path to a text file with learning material.")
    parser.add_argument("--topic", help="Learning topic title.")
    parser.add_argument("--max-checkpoints", type=int, default=3)
    parser.add_argument(
        "--max-attempts-per-checkpoint",
        type=int,
        default=0,
        help="Maximum attempts per checkpoint in this session. Use 0 to keep asking until passed.",
    )
    parser.add_argument("--source", default=None, help="Source label written to Notion.")
    parser.add_argument("--review-page", help="Existing Notion checkpoint page URL or page id to review.")
    parser.add_argument("--answer", help="Teach-back answer for non-interactive runs.")
    parser.add_argument("--env", default=".env", help="Path to the .env file.")
    parser.add_argument("--mock-llm", action="store_true", help="Use deterministic local checkpoint/verifier logic.")
    parser.add_argument("--dry-run", action="store_true", help="Do not call Notion; keep pages in memory.")
    return parser.parse_args()


def main() -> None:
    args = parse_args()
    material = ""
    material_path = Path(args.material) if args.material else None
    if material_path:
        material = material_path.read_text(encoding="utf-8")
    if not args.review_page and (not material_path or not args.topic):
        raise SystemExit("--material and --topic are required unless --review-page is provided.")
    if args.review_page and args.dry_run:
        raise SystemExit("--review-page needs real Notion access; remove --dry-run.")

    settings = Settings.load(args.env, require_notion=not args.dry_run, mock_llm=args.mock_llm)

    if args.dry_run:
        store = InMemoryLearningStore()
        print("Dry run enabled: Notion API calls are skipped.")
    else:
        store = NotionLearningStore(
            settings.notion_api_key or "",
            settings.notion_database_id or "",
            notion_version=settings.notion_version,
        )
        try:
            store.validate_database_schema()
        except NotionError as exc:
            raise SystemExit(str(exc)) from exc

    agent = ChironAgent(settings, store)
    if args.review_page:
        run_review_page(args, agent, store, material)
        return

    source = args.source or str(material_path)
    try:
        state = agent.start(
            topic=args.topic,
            material=material,
            source=source,
            max_checkpoints=args.max_checkpoints,
        )
    except NotionError as exc:
        raise SystemExit(str(exc)) from exc

    checkpoints = state.get("checkpoints", [])
    page_ids = state.get("notion_page_ids", [])
    print(f"Created {len(checkpoints)} checkpoint page(s).")
    for checkpoint, page_id in zip(checkpoints, page_ids):
        print(f"- {checkpoint.concept} -> {page_id}")

    for index, checkpoint in enumerate(checkpoints):
        state["current_checkpoint_index"] = index
        print("\n" + "=" * 72)
        print(f"Checkpoint {index + 1}/{len(checkpoints)}: {checkpoint.concept}")
        print(checkpoint.teach_back_question)

        session_attempt = 0
        while True:
            session_attempt += 1
            if args.max_attempts_per_checkpoint > 0 and session_attempt > args.max_attempts_per_checkpoint:
                print(f"\nStopped after {args.max_attempts_per_checkpoint} attempt(s) for this checkpoint.")
                break

            shown_attempt = state.get("attempt_counts", {}).get(index, 0) + 1
            if args.answer and session_attempt == 1:
                answer = args.answer.strip()
                print(f"\nYour teach-back answer (attempt {shown_attempt}): {answer}")
            else:
                answer = input(f"\nYour teach-back answer (attempt {shown_attempt}, or :quit to stop): ").strip()
            if answer.lower() in {":quit", "quit", "exit"}:
                print("\nStopped by user. Notion has been updated through the last completed attempt.")
                return
            if not answer:
                print("Empty answer recorded as an incomplete attempt.")
            try:
                state = agent.submit_answer(state, answer)
            except NotionError as exc:
                raise SystemExit(str(exc)) from exc
            verification = state.get("verification")
            if verification is None:
                continue

            status = "PASSED" if verification.passed else "NEEDS REVIEW"
            print(f"\nResult: {status} | mastery={verification.mastery_score:.2f}")
            print(verification.feedback)

            if verification.passed:
                break

            if args.answer and session_attempt == 1:
                print("\nSingle --answer run did not pass; rerun interactively to keep trying.")
                break

            reflection = state.get("reflection")
            if reflection and reflection.todos:
                print("Targeted todos:")
                for todo in reflection.todos:
                    print(f"- {todo}")
            print("\nTry once more using the feedback above.")

    print("\nDone. Check Notion for updated checkpoint status and page history.")


def run_review_page(args: argparse.Namespace, agent: ChironAgent, store: NotionLearningStore, extra_material: str) -> None:
    try:
        loaded = store.load_checkpoint_page(args.review_page)
    except NotionError as exc:
        raise SystemExit(str(exc)) from exc

    checkpoint = loaded["checkpoint"]
    topic = args.topic or loaded.get("topic") or checkpoint.concept
    material = "\n\n".join(part for part in [loaded.get("material", ""), extra_material] if part)
    state = {
        "topic": topic,
        "material": material,
        "source": loaded.get("source", ""),
        "checkpoints": [checkpoint],
        "notion_page_ids": [loaded["page_id"]],
        "current_checkpoint_index": 0,
        "attempt_counts": {0: int(loaded.get("attempt_count", 0))},
        "logs": [],
    }

    print("\n" + "=" * 72)
    print(f"Reviewing existing checkpoint: {checkpoint.concept}")
    print(checkpoint.teach_back_question)
    if checkpoint.pass_criteria:
        print("\nPass criteria:")
        for criterion in checkpoint.pass_criteria:
            print(f"- {criterion}")

    session_attempt = 0
    while True:
        session_attempt += 1
        if args.max_attempts_per_checkpoint > 0 and session_attempt > args.max_attempts_per_checkpoint:
            print(f"\nStopped after {args.max_attempts_per_checkpoint} attempt(s). The same Notion checkpoint page was updated.")
            return

        shown_attempt = state.get("attempt_counts", {}).get(0, 0) + 1
        if args.answer and session_attempt == 1:
            answer = args.answer.strip()
            print(f"\nYour teach-back answer (attempt {shown_attempt}): {answer}")
        else:
            answer = input(f"\nYour teach-back answer (attempt {shown_attempt}, or :quit to stop): ").strip()
        if answer.lower() in {":quit", "quit", "exit"}:
            print("\nStopped by user. The same Notion checkpoint page was updated through the last completed attempt.")
            return

        try:
            state = agent.submit_answer(state, answer)
        except NotionError as exc:
            raise SystemExit(str(exc)) from exc

        verification = state.get("verification")
        if verification:
            status = "PASSED" if verification.passed else "NEEDS REVIEW"
            print(f"\nResult: {status} | mastery={verification.mastery_score:.2f}")
            print(verification.feedback)
            if verification.passed:
                print("\nPassed. The same Notion checkpoint page was updated.")
                return

        if args.answer and session_attempt == 1:
            print("\nSingle --answer run did not pass; rerun interactively to keep trying.")
            return

        reflection = state.get("reflection")
        if reflection and reflection.todos:
            print("Targeted todos:")
            for todo in reflection.todos:
                print(f"- {todo}")
        print("\nTry once more using the feedback above.")


if __name__ == "__main__":
    main()
