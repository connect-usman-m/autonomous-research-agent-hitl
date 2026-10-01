import os
from langchain_groq import ChatGroq

llm =  ChatGroq(
        model=os.environ["GROQ_MODEL"],
        api_key=os.environ["GROQ_API_KEY"],
        temperature=0.3,
        max_tokens=None,
        reasoning_format="parsed",
        timeout=None,
        max_retries=2,
    )