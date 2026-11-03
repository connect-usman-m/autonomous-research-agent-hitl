"""Terminal demo: run the research graph with in-memory state.

The same graph the API serves, without FastAPI, SQLite or the UI. When the
critic is not confident, the graph pauses and the decision is asked here in
the terminal.

Run:  uv run python main.py "<question>"   (or it asks on startup)
"""

import sys

from langgraph.types import Command

from research_agent.graph import build_graph


def _ask_for_decision(state: dict) -> dict:
    question = state.get("question", "")
    confidence = state.get("confidence")
    evaluations = state.get("source_evaluations", [])
    reasoning = evaluations[-1].get("reasoning", "") if evaluations else ""

    print("\n--- paused at human review ---")
    if question:
        print(f"Question: {question}")
    if confidence is not None:
        print(f"Critic confidence: {confidence:.2f}")
    if reasoning:
        print(f"Why: {reasoning}")

    while True:
        answer = input("Approve or redirect? (a/r): ").strip().lower()
        if answer in ("a", "approve"):
            return {"decision": "approve"}
        if answer in ("r", "redirect"):
            feedback = input("Your feedback: ").strip()
            if feedback:
                return {"decision": "redirect", "feedback": feedback}
            print("A redirect needs feedback. Try again.")


def _report_update(node: str, update: dict) -> None:
    if node == "planner" and update.get("search_queries"):
        print(f"-> planner: {', '.join(update['search_queries'])}")
    elif node == "researcher":
        print(f"-> researcher: {len(update.get('sources', []))} sources")
    elif node == "critic":
        confidence = update.get("confidence")
        if confidence is not None:
            print(f"-> critic: confidence {confidence:.2f}")
    elif node == "synthesizer":
        print("-> synthesizer")


def run(question: str, max_rounds: int = 3) -> int:
    graph = build_graph()
    config = {"configurable": {"thread_id": "demo"}}
    print(f"\nQuestion: {question}")
    payload: object = {"question": question}

    for round_no in range(1, max_rounds + 1):
        for chunk in graph.stream(payload, config=config, stream_mode="updates"):
            for node, update in chunk.items():
                if node != "__interrupt__":
                    _report_update(node, update)

        pending = graph.get_state(config).next or ()
        if "human_review" not in pending:
            break
        if round_no == max_rounds:
            print(f"\nStopped after {max_rounds} review rounds.")
            return 1
        payload = Command(resume=_ask_for_decision(graph.get_state(config).values))
    else:
        print("Stopped: too many review rounds.")
        return 1

    answer = (graph.get_state(config).values or {}).get("final_answer", "")
    print("\n=== final answer ===\n")
    print(answer or "(no answer was produced)")
    return 0


def main() -> int:
    question = " ".join(sys.argv[1:]).strip()
    if not question:
        question = input("Research question: ").strip()
    if len(question) < 3:
        print("The question must be at least 3 characters.")
        return 2
    return run(question)


if __name__ == "__main__":
    raise SystemExit(main())
