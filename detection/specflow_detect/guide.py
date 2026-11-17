"""The assistant's product guide (Week 12): a pre-loaded user guide, or one the user uploads instead.

The guide is how the assistant answers "how do I..." questions about the product without inventing an answer:
it is split into sections at its headings, and a question is matched to the sections that share the most
informative words with it (a small BM25 ranking, no embeddings, no network). The assistant quotes the section
title it used, so a reader can check the answer against the guide.

Sources, in order of precedence:
  1. a guide uploaded through the API (POST /api/assistant/guide), stored in the SQLite store
  2. SPECFLOW_ASSISTANT_GUIDE, a path to a .md or .txt file
  3. the built-in assistant_guide/specflow_user_guide.md
"""
from __future__ import annotations

import math
import os
import re
from collections import Counter
from dataclasses import dataclass, field
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DEFAULT_GUIDE = ROOT / "assistant_guide" / "specflow_user_guide.md"
ENV_GUIDE = "SPECFLOW_ASSISTANT_GUIDE"
MAX_GUIDE_CHARS = 200_000
GUIDE_SUFFIXES = (".md", ".markdown", ".txt")

_STOP = set("""a an and are as at be by can do does for from has have how i if in into is it its me my of on or
our so that the their then there these this to up was we what when where which who why will with you your
should would could""".split())
_HEADING = re.compile(r"^(#{1,4})\s+(.+?)\s*#*\s*$")


@dataclass
class Section:
    title: str
    path: str          # "Parent > Child", for citing
    text: str
    tokens: Counter = field(default_factory=Counter, repr=False)


@dataclass
class Guide:
    name: str
    source: str        # "built-in" | "uploaded" | "file"
    sections: list[Section]
    uploaded_at: str | None = None

    def meta(self) -> dict:
        return {"name": self.name, "source": self.source, "uploaded_at": self.uploaded_at,
                "sections": [s.path for s in self.sections], "characters": sum(len(s.text) for s in self.sections)}

    def search(self, query: str, k: int = 3) -> list[dict]:
        """Sections ranked by BM25 over their words, title words counted three times. Empty if nothing matches."""
        q = [t for t in _tokens(query) if t not in _STOP]
        if not q or not self.sections:
            return []
        n = len(self.sections)
        avg = sum(sum(s.tokens.values()) for s in self.sections) / n or 1.0
        df = Counter(t for s in self.sections for t in set(s.tokens))
        scored = []
        for s in self.sections:
            length = sum(s.tokens.values()) or 1
            score = 0.0
            for t in q:
                tf = s.tokens.get(t, 0)
                if not tf:
                    continue
                idf = math.log(1 + (n - df[t] + 0.5) / (df[t] + 0.5))
                score += idf * tf * 2.2 / (tf + 1.2 * (0.25 + 0.75 * length / avg))
            if score > 0:
                scored.append((score, s))
        scored.sort(key=lambda x: -x[0])
        return [{"title": s.title, "path": s.path, "text": s.text, "score": round(sc, 3)} for sc, s in scored[:k]]


def _tokens(text: str) -> list[str]:
    out = []
    for w in re.findall(r"[a-z0-9]+", text.lower()):
        # light stemming so "uploading" finds "upload" and "findings" finds "finding"
        for suf in ("ing", "ed", "es", "s"):
            if len(w) > len(suf) + 3 and w.endswith(suf):
                w = w[: -len(suf)]
                break
        out.append(w)
    return out


def parse_guide(text: str, name: str, source: str, uploaded_at: str | None = None) -> Guide:
    """Split at markdown headings. A plain-text file with no headings becomes sections of ~6 paragraphs."""
    text = text.replace("\r\n", "\n")[:MAX_GUIDE_CHARS]
    lines = text.split("\n")
    sections: list[Section] = []
    stack: list[tuple[int, str]] = []
    title, buf = None, []

    def flush():
        body = "\n".join(buf).strip()
        if title and body:
            path = " > ".join(t for _, t in stack[1:]) or title   # the H1 is the document title, not a path step
            sections.append(Section(title, path, body))

    for line in lines:
        m = _HEADING.match(line)
        if m:
            flush()
            level, title = len(m.group(1)), m.group(2).strip()
            stack = [x for x in stack if x[0] < level] + [(level, title)]
            buf = []
        else:
            buf.append(line)
    flush()
    if not sections:   # no headings: chunk by paragraphs
        paras = [p.strip() for p in re.split(r"\n\s*\n", text) if p.strip()]
        for i in range(0, len(paras), 6):
            chunk = paras[i:i + 6]
            first = re.sub(r"\s+", " ", chunk[0])[:60]
            sections.append(Section(first, f"Part {i // 6 + 1}: {first}", "\n\n".join(chunk)))
    for s in sections:
        s.tokens = Counter(_tokens(s.text) + _tokens(s.title) * 3)
    return Guide(name=name, source=source, sections=sections, uploaded_at=uploaded_at)


def load_guide(store=None) -> Guide:
    if store is not None:
        up = store.get_guide()
        if up:
            return parse_guide(up["text"], up["name"], "uploaded", up.get("uploaded_at"))
    env = os.environ.get(ENV_GUIDE)
    if env and Path(env).is_file():
        return parse_guide(Path(env).read_text(encoding="utf-8-sig"), Path(env).name, "file")
    return parse_guide(DEFAULT_GUIDE.read_text(encoding="utf-8"), DEFAULT_GUIDE.name, "built-in")


def check_upload(filename: str, raw: bytes) -> str:
    """Validate an uploaded guide and return its text. Raises ValueError with a message for the user."""
    if Path(filename).suffix.lower() not in GUIDE_SUFFIXES:
        raise ValueError(f"a guide must be a {', '.join(GUIDE_SUFFIXES)} file")
    if len(raw) > MAX_GUIDE_CHARS * 2:
        raise ValueError(f"the guide is too large (limit {MAX_GUIDE_CHARS // 1000}k characters)")
    try:
        text = raw.decode("utf-8-sig")
    except UnicodeDecodeError as exc:
        raise ValueError("the guide must be UTF-8 text") from exc
    if len(text.strip()) < 40:
        raise ValueError("the guide is empty or too short to answer anything from")
    return text
