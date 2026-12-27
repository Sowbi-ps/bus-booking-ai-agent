"""Turns text into embeddings: lists of numbers that represent its meaning."""

from dotenv import load_dotenv
from openai import OpenAI

load_dotenv()  # reads OPENAI_API_KEY from the .env file

EMBEDDING_MODEL = "text-embedding-3-small"  # gives 1,536 numbers per text


def embed(texts: list[str]) -> list[str]:
    """Return one embedding per text, written the way pgvector reads it: [0.1,0.2,...]"""
    response = OpenAI().embeddings.create(model=EMBEDDING_MODEL, input=texts)
    return [str(item.embedding) for item in response.data]
