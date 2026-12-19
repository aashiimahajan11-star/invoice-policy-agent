"""Retrieval over the company policy documents (the "R" in RAG).

Each policy file in policies/ is split into sections at its "## " headings.
Every section has an ID (e.g. "EXP-2") that the agent must cite in its report.

Sections are ranked with BM25, a standard keyword-relevance algorithm. It runs
locally, needs no API key, costs nothing per query, and gives the same result
every time, which keeps retrieval auditable and testable.
"""

import math
import re
from collections import Counter
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

POLICY_DIR = Path(__file__).resolve().parent / "policies"

_SECTION_RE = re.compile(r"^##\s+([A-Z]+-\d+)\s+(.+)$")
_TOKEN_RE = re.compile(r"[a-z0-9]+")

# Very common words that carry no meaning for matching.
STOPWORDS = frozenset(
    "a an and are as at be before by can do does for from has have how i if in "
    "is it its may must not of on or our over the their there this to under "
    "was we what when where which who will with".split()
)


@dataclass(frozen=True)
class Section:
    section_id: str
    title: str
    source: str
    text: str


def tokenize(text: str) -> list[str]:
    """Lowercase words, with stopwords removed and a light plural strip."""
    tokens = []
    for tok in _TOKEN_RE.findall(text.lower()):
        if tok in STOPWORDS:
            continue
        if len(tok) > 4 and tok.endswith("s") and not tok.endswith("ss"):
            tok = tok[:-1]
        tokens.append(tok)
    return tokens


def load_sections(policy_dir: Path = POLICY_DIR) -> list[Section]:
    """Split every policy markdown file into one Section per '## ID Title' heading."""
    sections = []
    for path in sorted(policy_dir.glob("*.md")):
        current = None
        body: list[str] = []
        for line in path.read_text(encoding="utf-8").splitlines():
            match = _SECTION_RE.match(line)
            if match:
                if current:
                    sections.append(Section(*current, path.name, " ".join(body).strip()))
                current, body = (match.group(1), match.group(2).strip()), []
            elif current and line.strip():
                body.append(line.strip())
        if current:
            sections.append(Section(*current, path.name, " ".join(body).strip()))

    ids = [s.section_id for s in sections]
    duplicates = {i for i in ids if ids.count(i) > 1}
    if duplicates:
        raise ValueError(f"Duplicate policy section IDs: {sorted(duplicates)}")
    return sections


class PolicyIndex:
    """BM25 index over policy sections."""

    def __init__(self, sections: list[Section], k1: float = 1.5, b: float = 0.75):
        if not sections:
            raise ValueError("No policy sections to index.")
        self.sections = sections
        self.k1, self.b = k1, b
        # The title is counted twice so a heading match outranks a passing mention.
        self._docs = [Counter(tokenize(f"{s.title} {s.title} {s.text}")) for s in sections]
        self._lengths = [sum(doc.values()) for doc in self._docs]
        self._avg_len = sum(self._lengths) / len(self._lengths)
        df = Counter(term for doc in self._docs for term in doc)
        n = len(sections)
        self._idf = {t: math.log(1 + (n - f + 0.5) / (f + 0.5)) for t, f in df.items()}

    def _score(self, query_terms: list[str], i: int) -> float:
        doc, length = self._docs[i], self._lengths[i]
        score = 0.0
        for term in query_terms:
            tf = doc.get(term, 0)
            if tf:
                norm = tf + self.k1 * (1 - self.b + self.b * length / self._avg_len)
                score += self._idf[term] * tf * (self.k1 + 1) / norm
        return score

    def search(self, query: str, k: int = 3) -> list[dict]:
        """Return up to k sections that share terms with the query, best first."""
        terms = tokenize(query)
        scored = [(self._score(terms, i), i) for i in range(len(self.sections))]
        scored = sorted((s for s in scored if s[0] > 0), key=lambda s: (-s[0], s[1]))[:k]
        return [
            {
                "section_id": self.sections[i].section_id,
                "title": self.sections[i].title,
                "source": self.sections[i].source,
                "text": self.sections[i].text,
                "score": round(score, 3),
            }
            for score, i in scored
        ]


@lru_cache(maxsize=1)
def get_index() -> PolicyIndex:
    """Build the index once per process."""
    return PolicyIndex(load_sections())


def known_section_ids() -> set[str]:
    return {s.section_id for s in get_index().sections}
