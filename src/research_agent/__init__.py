from pathlib import Path

from dotenv import load_dotenv

# Load the project-root .env before any module reads os.environ.
# parents[2] = project root (research_agent -> src -> root).
load_dotenv(Path(__file__).resolve().parents[2] / ".env", override=True)

from research_agent.services.tracing import configure  # noqa: E402

configure()  # validates the LangSmith settings once, before anything is traced