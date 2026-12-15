"""Skill matching between a listing and your profile."""
from __future__ import annotations

import json
import re
from pathlib import Path

# Canonical skill -> spellings to look for in a listing (lower case).
SKILL_ALIASES: dict[str, list[str]] = {
    "python": ["python"],
    "typescript": ["typescript", "ts"],
    "javascript": ["javascript", "js", "es6"],
    "react": ["react", "react.js", "reactjs"],
    "react native": ["react native", "react-native"],
    "expo": ["expo"],
    "next.js": ["next.js", "nextjs"],
    "node.js": ["node.js", "nodejs", "node"],
    "fastapi": ["fastapi"],
    "django": ["django"],
    "flask": ["flask"],
    "sql": ["sql"],
    "postgresql": ["postgresql", "postgres"],
    "pgvector": ["pgvector"],
    "vector database": ["vector database", "vector db", "pinecone", "weaviate", "qdrant", "chroma", "milvus"],
    "llm": ["llm", "llms", "large language model", "large language models", "gpt", "openai api", "anthropic api", "claude api"],
    "rag": ["rag", "retrieval-augmented", "retrieval augmented"],
    "agents": ["agent", "agents", "agentic", "tool calling", "function calling"],
    "evals": ["evals", "llm evaluation", "evaluation framework", "eval harness"],
    "langchain": ["langchain", "langgraph"],
    "embeddings": ["embedding", "embeddings", "sentence-transformers"],
    "pytorch": ["pytorch"],
    "scikit-learn": ["scikit-learn", "sklearn"],
    "mlops": ["mlops", "mlflow", "dvc"],
    "pyspark": ["pyspark", "spark"],
    "c#": ["c#", "csharp"],
    ".net": [".net", "dotnet", "asp.net"],
    "java": ["java"],
    "go": ["golang"],
    "rest api": ["restful", "rest api", "rest apis", "rest/json"],
    "graphql": ["graphql"],
    "docker": ["docker", "containers"],
    "kubernetes": ["kubernetes", "k8s"],
    "aws": ["aws", "amazon web services"],
    "gcp": ["gcp", "google cloud"],
    "azure": ["azure"],
    "ci/cd": ["ci/cd", "github actions", "continuous integration"],
    "testing": ["unit test", "unit tests", "testing", "jest", "pytest", "tdd"],
    "git": ["git", "github"],
    "linux": ["linux", "ubuntu"],
    "playwright": ["playwright"],
    "tailwind": ["tailwind", "nativewind"],
}


def _found(low: str, alias: str) -> bool:
    return re.search(r"(?<![a-z0-9#+.])" + re.escape(alias) + r"(?![a-z0-9#+])", low) is not None


def skills_in(text: str) -> list[str]:
    low = text.lower()
    found = {k for k, aliases in SKILL_ALIASES.items() if any(_found(low, a) for a in aliases)}
    # "React Native" alone should not also count as a request for web React.
    if "react" in found and not re.search(r"\breact(?:\.js|js)?\b(?![- ]native)", low):
        found.discard("react")
    return sorted(found)


def load_profile(path: str | Path | None = None) -> dict:
    path = Path(path) if path else Path(__file__).with_name("profile.json")
    return json.loads(Path(path).read_text(encoding="utf-8"))


def match(text: str, profile: dict) -> tuple[list[str], list[str]]:
    """Return (skills you have that the listing asks for, skills it asks for that you lack)."""
    wanted = skills_in(text)
    have = {s.lower() for s in profile["skills"]}
    return [s for s in wanted if s in have], [s for s in wanted if s not in have]
