import re
from difflib import SequenceMatcher
def normalize(text: str) -> str:
    text = text.lower()
    text = re.sub(r"[^\w\s]", " ", text)
    return " ".join(text.split())
def similarity_score(text_a: str, text_b: str) -> float:
    a = normalize(text_a)
    b = normalize(text_b)
    if not a or not b:
        return 0.0
    return round(SequenceMatcher(None, a, b).ratio(), 4)
# Small, explicit lexical mappings; this is not an embedding or semantic model.
# Negation and numeric tokens deliberately survive normalization.
_STOPWORDS = set("the a an shall must should be able to is are of for by with their its".split())
_ALIASES = {
    "users": "user", "passwords": "password", "files": "file", "records": "record",
    "logs": "log", "logging": "log", "keep": "retain", "store": "retain",
    "seconds": "second", "secs": "second", "sec": "second", "s": "second",
    "minutes": "minute", "mins": "minute", "min": "minute",
    "application": "system", "software": "system", "authenticate": "login",
    "authentication": "login", "signin": "login",
    "required": "require", "requires": "require", "accessing": "access",
    "accounts": "account", "encrypting": "encrypt", "encrypted": "encrypt",
}


def candidate_tokens(text: str) -> set[str]:
    """Order-independent tokens; keep decimals/comparators and negation for review.

    No numeric equality gate: 2 s versus 5 s can be a conflict candidate.
    """
    text = text.casefold().replace("cannot", "can not").replace("n't", " not")
    text = re.sub(r"\b(?:sign[ -]+in|log[ -]+in)\b", "login", text)
    raw = re.findall(r"\d+(?:\.\d+)?|[<>]=?|[^\W\d_]+", text)
    return {_ALIASES.get(t, t) for t in raw if t not in _STOPWORDS}


def token_similarity_score(text_a: str, text_b: str) -> float:
    """Sørensen–Dice overlap over canonical token sets (0..1)."""
    a, b = candidate_tokens(text_a), candidate_tokens(text_b)
    return round(2 * len(a & b) / (len(a) + len(b)), 4) if a and b else 0.0


def candidate_score(text_a: str, text_b: str, method: str = "sequence") -> float:
    if method == "sequence":
        return similarity_score(text_a, text_b)
    if method == "token":
        return token_similarity_score(text_a, text_b)
    if method == "hybrid":
        # Union of lexical signals prioritizes recall; downstream analysis confirms meaning.
        return max(similarity_score(text_a, text_b), token_similarity_score(text_a, text_b))
    raise ValueError("method must be sequence, token, or hybrid")


def detect_candidates(requirements: list[dict], threshold: float = 0.65, *, method: str = "sequence") -> list[dict]:
    if not 0 <= threshold <= 1:
        raise ValueError("threshold must be between 0 and 1")
    candidate_score("", "", method)  # validate even for empty input
    candidates = []
    for i, first in enumerate(requirements):
        for second in requirements[i + 1:]:
            if not normalize(first["text"]) or not normalize(second["text"]):
                continue
            score = candidate_score(first["text"], second["text"], method)
            if score >= threshold:
                candidates.append({
                    "id_a": first["requirement_id"],
                    "id_b": second["requirement_id"],
                    "similarity": score,
                    "suspected_type": "duplicate",
                })

    return candidates
