import os

# Nodes import the Groq client at import time; dummy values keep tests offline
for key in ("GROQ_API_KEY", "GROQ_MODEL", "TAVILY_API_KEY"):
    os.environ.setdefault(key, "test")