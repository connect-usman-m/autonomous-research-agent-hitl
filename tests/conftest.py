import os

# Nodes import the Groq client at import time; dummy values keep tests offline
for key in ("GROQ_API_KEY", "GROQ_MODEL", "TAVILY_API_KEY"):
    os.environ.setdefault(key, "test")

import research_agent  # noqa: E402,F401  (loads the real .env, which may enable tracing)

# Tests must never send traces to LangSmith, whatever .env says
os.environ["LANGSMITH_TRACING"] = "false"