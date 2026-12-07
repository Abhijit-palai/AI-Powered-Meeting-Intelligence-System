"""
llm.py
Small helper that creates the chat model used by every LLM component.

Run this file directly to test your API key:
    python llm.py
"""

import os

from dotenv import load_dotenv
from langchain.chat_models import init_chat_model

load_dotenv()  # reads GROQ_API_KEY / GOOGLE_API_KEY from the .env file

# Choose the provider here (or set LLM_PROVIDER in .env)
PROVIDER = os.getenv("LLM_PROVIDER", "groq")  # "groq" or "gemini"

# Check the provider's docs for current model names; these may change over time.
MODELS = {
    "groq": ("llama-3.3-70b-versatile", "groq"),
    "gemini": ("gemini-2.5-flash", "google_genai"),
}


def get_model(provider: str = PROVIDER):
    """Return a ready-to-use chat model. temperature=0 gives consistent extraction."""
    if provider not in MODELS:
        raise ValueError(f"Unknown provider '{provider}'. Use 'groq' or 'gemini'.")

    model_name, model_provider = MODELS[provider]
    return init_chat_model(
        model_name,
        model_provider=model_provider,
        temperature=0,
    )


def invoke_and_parse(model, prompt, parser, variables: dict, retries: int = 2):
    """
    Shared pattern for every LLM component:
        prompt -> model.invoke() -> PydanticOutputParser -> validated object

    Retries once if the LLM returns something that fails Pydantic validation.
    """
    messages = prompt.format_messages(**variables)
    last_error = None

    for _ in range(retries):
        response = model.invoke(messages)
        text = response.content
        if isinstance(text, list):  # some providers return a list of content blocks
            text = "".join(p.get("text", "") if isinstance(p, dict) else str(p) for p in text)
        try:
            return parser.parse(text)
        except Exception as e:  # invalid JSON or failed validation
            last_error = e

    raise ValueError(f"LLM output failed validation after {retries} attempts: {last_error}")


if __name__ == "__main__":
    model = get_model()
    response = model.invoke("hello")
    print(response.content)