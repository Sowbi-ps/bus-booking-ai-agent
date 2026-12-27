"""Reads the policy files and stores each section in the database.

Run it once, and again whenever you change a policy:
    .venv/bin/python load_policies.py
"""

from pathlib import Path

from embeddings import embed
from main import connect

POLICY_FOLDER = Path(__file__).parent / "policies"


def read_sections():
    """Split every file at its '## ' headings. Each heading becomes one section."""
    sections = []
    for file in sorted(POLICY_FOLDER.glob("*.md")):
        intro, *parts = file.read_text(encoding="utf-8").split("\n## ")
        topic = intro.removeprefix("# ").strip()
        for part in parts:
            heading, content = part.split("\n", 1)
            sections.append((f"{topic}: {heading.strip()}", content.strip()))
    return sections


def load_policies() -> int:
    sections = read_sections()
    embeddings = embed([f"{title}\n{content}" for title, content in sections])

    with connect() as db:  # one transaction, so the old policies stay if anything fails
        db.execute("DELETE FROM policies")
        for (title, content), embedding in zip(sections, embeddings, strict=True):
            db.execute(
                "INSERT INTO policies (title, content, embedding) VALUES (%s, %s, %s)",
                (title, content, embedding),
            )
    return len(sections)


if __name__ == "__main__":
    print(f"Stored {load_policies()} policy sections")
