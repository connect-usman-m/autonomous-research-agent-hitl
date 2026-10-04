import uvicorn

from research_agent.api.settings import get_settings


def main() -> None:
    settings = get_settings()
    # One worker only: runs execute in-process and share one SQLite database
    uvicorn.run("research_agent.api.app:app", host=settings.host, port=settings.port, workers=1)


if __name__ == "__main__":
    main()