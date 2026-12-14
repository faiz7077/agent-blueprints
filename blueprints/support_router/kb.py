"""A tiny keyword retriever over Markdown docs: no embeddings, no vector database.

Docs are split at headings. Each question is scored against each section by word overlap,
weighted so rare words count more. Good enough for a few hundred sections, and easy to replace.
"""
from __future__ import annotations

import math
import re
from dataclasses import dataclass
from pathlib import Path

STOP = set("""a an and are as at be by can do does for from how i if in is it my of on or so that the this
to was what when where which who why will with you your""".split())


def words(text: str) -> list[str]:
    return [w for w in re.findall(r"[a-z0-9_\-]+", text.lower()) if w not in STOP and len(w) > 1]


@dataclass
class Section:
    source: str
    title: str
    text: str


def load_sections(docs_dir: str | Path, exclude: tuple[str, ...] = ()) -> list[Section]:
    """Split every Markdown file under docs_dir into sections.

    `exclude` takes glob patterns relative to docs_dir. Leave out internal pages (style guides,
    postmortems) whose wording looks like an answer but is not one a customer should get.
    """
    out: list[Section] = []
    root = Path(docs_dir)
    for path in sorted(root.rglob("*.md")):
        rel = path.relative_to(root)
        if any(part.startswith("_") for part in rel.parts) or any(rel.match(g) for g in exclude):
            continue
        title, buf = path.stem, []
        for line in path.read_text().splitlines():
            if re.match(r"^#{1,3} ", line):
                if "".join(buf).strip():
                    out.append(Section(str(path), title, "\n".join(buf).strip()))
                title, buf = line.lstrip("# ").strip(), [line]
            else:
                buf.append(line)
        if "".join(buf).strip():
            out.append(Section(str(path), title, "\n".join(buf).strip()))
    return out


class Retriever:
    def __init__(self, sections: list[Section]):
        self.sections = sections
        self.doc_words = [set(words(s.title + " " + s.text)) for s in sections]
        n = len(sections)
        df: dict[str, int] = {}
        for ws in self.doc_words:
            for w in ws:
                df[w] = df.get(w, 0) + 1
        self.idf = {w: math.log(1 + n / c) for w, c in df.items()}

    def search(self, query: str, k: int = 3) -> list[Section]:
        q = set(words(query))
        scored = []
        for s, ws in zip(self.sections, self.doc_words):
            score = sum(self.idf.get(w, 0.0) for w in q & ws)
            score += 0.5 * sum(self.idf.get(w, 0.0) for w in q & set(words(s.title)))
            if score > 0:
                scored.append((score, s))
        scored.sort(key=lambda t: -t[0])
        return [s for _, s in scored[:k]]
