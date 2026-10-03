"""Diagnose why traces are not reaching LangSmith.

Run from the project root:   uv run python scripts/check_langsmith.py
"""

import os
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

import research_agent  # noqa: E402,F401  (loads .env and validates the settings)
from research_agent.services import tracing  # noqa: E402


def mask(value: str | None) -> str:
    if not value:
        return "MISSING"
    return f"{value[:6]}…{value[-3:]} ({len(value)} chars)"


def step(ok: bool, text: str) -> None:
    print(f"  [{'OK' if ok else 'FAIL'}] {text}")


print("1. Settings read from .env")
tracing_flag = os.environ.get("LANGSMITH_TRACING")
api_key = os.environ.get("LANGSMITH_API_KEY")
project = os.environ.get("LANGSMITH_PROJECT") or tracing.DEFAULT_PROJECT
endpoint = os.environ.get("LANGSMITH_ENDPOINT") or "https://api.smith.langchain.com (default, US)"
step(str(tracing_flag).lower() == "true", f"LANGSMITH_TRACING = {tracing_flag!r}  (must be exactly: true)")
step(bool(api_key), f"LANGSMITH_API_KEY = {mask(api_key)}")
print(f"       LANGSMITH_PROJECT  = {project}")
print(f"       LANGSMITH_ENDPOINT = {endpoint}")

if not tracing.tracing_enabled():
    print("\nTracing is OFF inside the app. Fix .env (it must be the file in the project root,")
    print("named exactly '.env'), then restart Streamlit.")
    sys.exit(1)

print("\n2. Authentication")
from langsmith import Client  # noqa: E402

client = Client()
try:
    list(client.list_projects(limit=1))
    step(True, "the API key was accepted")
except Exception as exc:  # noqa: BLE001
    step(False, f"{type(exc).__name__}: {str(exc)[:300]}")
    print("\n  Most likely causes:")
    print("  - EU account: add LANGSMITH_ENDPOINT=https://eu.api.smith.langchain.com to .env")
    print("  - the key was copied wrongly or revoked: create a new one in LangSmith > Settings > API Keys")
    sys.exit(1)

print("\n3. Sending a test trace through the app's own tracing code")
with tracing.trace_segment(kind="check", thread_id="langsmith-check", question="connectivity check") as seg:
    seg.set_outcome(status="completed", node_path=["check"])
step(bool(seg.trace_id), f"root trace created: {seg.trace_id}")
step(bool(seg.url), f"trace URL: {seg.url or 'could not be resolved (upload may have failed)'}")

print("\n4. Looking for the trace in your project")
found = False
for _ in range(8):
    try:
        found = any(True for _ in client.list_runs(project_name=project, limit=1, is_root=True))
    except Exception as exc:  # noqa: BLE001
        print(f"  lookup failed: {type(exc).__name__}: {str(exc)[:200]}")
        break
    if found:
        break
    time.sleep(2)
step(found, f"project '{project}' contains traces" if found else f"no traces found in project '{project}'")

if found:
    print("\nEverything works. Open LangSmith > Tracing > project:", project)
    print("(Check the time-range filter, and that you are in the same workspace as the API key.)")
else:
    print("\nThe app code ran but nothing arrived. Look above this output for 'Failed to ...' lines")
    print("from langsmith: they name the real error (usually a wrong endpoint or a workspace mismatch).")