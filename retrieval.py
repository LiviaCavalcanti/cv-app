"""
retrieval.py
Semantic similarity search over the jobs CSV using TF-IDF + cosine similarity.
Returns the top-k most similar past job descriptions given a new job posting.
"""

from __future__ import annotations

import csv
import json
from pathlib import Path
from typing import Optional

import numpy as np


# ---------------------------------------------------------------------------
# Lightweight TF-IDF (no external ML deps required for retrieval)
# Falls back to simple keyword overlap if numpy unavailable.
# ---------------------------------------------------------------------------

def _tokenize(text: str) -> list[str]:
    import re
    return re.findall(r"[a-zA-Z0-9]+", text.lower())


def _tfidf_vectors(docs: list[str]) -> np.ndarray:
    """Compute a simple TF-IDF matrix for a list of documents."""
    from collections import Counter
    import math

    tokenized = [_tokenize(d) for d in docs]
    vocab: dict[str, int] = {}
    for tokens in tokenized:
        for t in tokens:
            if t not in vocab:
                vocab[t] = len(vocab)
    V = len(vocab)
    N = len(docs)

    # TF matrix
    tf = np.zeros((N, V), dtype=np.float32)
    for i, tokens in enumerate(tokenized):
        counts = Counter(tokens)
        total = len(tokens) or 1
        for t, c in counts.items():
            tf[i, vocab[t]] = c / total

    # IDF vector
    idf = np.zeros(V, dtype=np.float32)
    for j, term in enumerate(vocab):
        df = sum(1 for tokens in tokenized if term in tokens)
        idf[j] = math.log((N + 1) / (df + 1)) + 1.0

    tfidf = tf * idf[np.newaxis, :]

    # L2 normalise rows
    norms = np.linalg.norm(tfidf, axis=1, keepdims=True)
    norms[norms == 0] = 1.0
    return tfidf / norms


def _cosine_similarity(query_vec: np.ndarray, matrix: np.ndarray) -> np.ndarray:
    return matrix @ query_vec


# ---------------------------------------------------------------------------
# Public API
# ---------------------------------------------------------------------------

class JobRetriever:
    """
    Loads the jobs CSV and finds the most similar past entries to a new job posting.

    Parameters
    ----------
    csv_path : path to jobs.csv
    text_columns : which CSV columns to concatenate for similarity matching
    """

    def __init__(
        self,
        csv_path: str | Path,
        text_columns: tuple[str, ...] = (
            "title", "job_description", "company_description", "tech_stack", "domain"
        ),
    ) -> None:
        self.csv_path = Path(csv_path)
        self.text_columns = text_columns
        self.rows: list[dict] = []
        self._matrix: Optional[np.ndarray] = None
        self._load()

    # ------------------------------------------------------------------
    def _load(self) -> None:
        with open(self.csv_path, newline="", encoding="utf-8") as f:
            reader = csv.DictReader(f)
            self.rows = [row for row in reader]

        if not self.rows:
            print("no rows found")
            return

        docs = [self._row_to_text(r) for r in self.rows]
        self._matrix = _tfidf_vectors(docs)

    def _row_to_text(self, row: dict) -> str:
        parts = [row.get(col, "") for col in self.text_columns]
        return " ".join(parts)

    # ------------------------------------------------------------------
    def find_similar(self, query: str, top_k: int = 3) -> list[dict]:
        """
        Return top_k most similar job rows (including similarity score).
        Rows that have an adapted_cv_path are ranked higher.
        """
        if not self.rows or self._matrix is None:
            return []

        all_docs = [self._row_to_text(r) for r in self.rows] + [query]
        full_matrix = _tfidf_vectors(all_docs)
        query_vec = full_matrix[-1]
        scores = _cosine_similarity(query_vec, full_matrix[:-1])

        # Bonus for rows that already have an adapted CV stored
        for i, row in enumerate(self.rows):
            if row.get("adapted_cv_path", "").strip():
                scores[i] *= 1.15

        ranked = sorted(
            enumerate(scores), key=lambda x: x[1], reverse=True
        )[:top_k]

        results = []
        for idx, score in ranked:
            entry = dict(self.rows[idx])
            entry["_similarity"] = float(score)
            results.append(entry)

        return results

    # ------------------------------------------------------------------
    def add_entry(self, entry: dict) -> None:
        """Append a new job entry to the CSV and refresh the index."""
        # Assign next id
        max_id = max((int(r.get("id", 0)) for r in self.rows), default=0)
        entry["id"] = str(max_id + 1)

        # Ensure all expected fields exist
        fieldnames = list(entry.keys())
        if not self.rows:
            with open(self.csv_path, "w", newline="", encoding="utf-8") as f:
                writer = csv.DictWriter(f, fieldnames=fieldnames)
                writer.writeheader()
                writer.writerow(entry)
        else:
            # Read existing fieldnames from file header
            with open(self.csv_path, newline="", encoding="utf-8") as f:
                existing_fields = csv.DictReader(f).fieldnames or []

            with open(self.csv_path, "a", newline="", encoding="utf-8") as f:
                writer = csv.DictWriter(f, fieldnames=existing_fields)
                writer.writerow({k: entry.get(k, "") for k in existing_fields})
                print("Succesfully written")

        # Reload index
        self.rows.append(entry)
        docs = [self._row_to_text(r) for r in self.rows]
        self._matrix = _tfidf_vectors(docs)

    def update_cv_path(self, job_id: str, cv_path: str) -> None:
        """Update the adapted_cv_path column for a job entry in the CSV."""
        rows = []
        fieldnames = []
        with open(self.csv_path, newline="", encoding="utf-8") as f:
            reader = csv.DictReader(f)
            fieldnames = reader.fieldnames or []
            for row in reader:
                if row.get("id") == job_id:
                    row["adapted_cv_path"] = cv_path
                rows.append(row)

        with open(self.csv_path, "w", newline="", encoding="utf-8") as f:
            writer = csv.DictWriter(f, fieldnames=fieldnames)
            writer.writeheader()
            writer.writerows(rows)

        # Update in-memory
        for r in self.rows:
            if r.get("id") == job_id:
                r["adapted_cv_path"] = cv_path


