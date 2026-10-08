import re
from difflib import SequenceMatcher
def normalize(text: str) -> str:
    text = text.lower()
    text = re.sub(r"[^\w\s]", " ", text)
    return " ".join(text.split())
def similarity_score(text_a: str, text_b: str) -> float:
    a = normalize(text_a)
    b = normalize(text_b)
    return round(SequenceMatcher(None, a, b).ratio(), 4)
def detect_candidates(requirements: list[dict], threshold: float = 0.65) -> list[dict]:
    candidates = []
    for i, first in enumerate(requirements):
        for second in requirements[i + 1:]:
            score = similarity_score(first["text"], second["text"])
            if score >= threshold:
                candidates.append({
                    "id_a": first["requirement_id"],
                    "id_b": second["requirement_id"],
                    "similarity": score,
                    "suspected_type": "duplicate",
                })

    return candidates
