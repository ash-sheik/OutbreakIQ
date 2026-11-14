"""Groq client configuration for OutbreakIQ."""

import os

from dotenv import load_dotenv
from groq import Groq


load_dotenv()

GROQ_MODEL = os.getenv(
    "GROQ_MODEL",
    "openai/gpt-oss-120b",
).strip()


def get_groq_client() -> Groq:
    """Create and return an authenticated Groq client."""

    api_key = os.getenv("GROQ_API_KEY")

    if not api_key:
        raise RuntimeError(
            "GROQ_API_KEY is missing. "
            "Add it to the project .env file."
        )

    return Groq(
        api_key=api_key,
        timeout=120.0,
        max_retries=1,
    )