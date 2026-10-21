"""
pipeline.py
Orchestrates the full CV adaptation pipeline:

  1. Load base CV profile
  2. Retrieve similar past job applications
  3. Adapt each CV section independently via LLM
  4. Quality-check the full adapted CV
  5. Run refinement iteration if quality is below threshold
  6. Assemble final CV data structure
  7. Render to HTML

The pipeline is section-granular: each adaptation call is small and focused,
making it easier to debug and iterate.
"""

from __future__ import annotations

import copy
import json
import re
from datetime import date
from pathlib import Path
from typing import Any, Optional

from llm_client import OllamaClient
from prompts import (
    build_summary_prompt,
    build_bullets_prompt,
    build_skills_prompt,
    build_project_selection_prompt,
    build_quality_check_prompt,
    build_job_analysis_prompt,
)
from retrieval import JobRetriever
from renderer import render_cv


# ---------------------------------------------------------------------------
# Defaults
# ---------------------------------------------------------------------------

QUALITY_THRESHOLD = 7.0       # minimum average score before triggering refinement
MAX_REFINEMENT_ITERATIONS = 2  # max extra LLM passes


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _parse_bullets(text: str) -> list[str]:
    """Parse LLM bullet output into a clean list."""
    lines = [l.strip() for l in text.splitlines() if l.strip()]
    bullets = []
    for line in lines:
        line = re.sub(r"^[•\-\*]\s*", "", line).strip()
        if line:
            bullets.append(line)
    return bullets


def _avg_quality(scores: dict) -> float:
    vals = [v for k, v in scores.items() if k.endswith("_score")]
    return sum(vals) / len(vals) if vals else 0.0


# ---------------------------------------------------------------------------
# Main pipeline
# ---------------------------------------------------------------------------

class CVAdaptationPipeline:
    """
    Parameters
    ----------
    base_cv_path   : path to base_cv.json
    jobs_csv_path  : path to jobs.csv
    output_dir     : where to write final HTML output
    model          : Ollama model tag
    ollama_url     : Ollama server base URL
    top_k          : how many similar jobs to retrieve
    """

    def __init__(
        self,
        base_cv_path: str | Path,
        jobs_csv_path: str | Path,
        output_dir: str | Path = "output",
        model: str = "mistral",
        ollama_url: str = "http://localhost:11434",
        top_k: int = 3,
    ) -> None:
        self.base_cv_path = Path(base_cv_path)
        self.output_dir = Path(output_dir)
        self.output_dir.mkdir(parents=True, exist_ok=True)
        self.top_k = top_k

        self.llm = OllamaClient(model=model, base_url=ollama_url)
        self.retriever = JobRetriever(jobs_csv_path)

        with open(self.base_cv_path, encoding="utf-8") as f:
            self.base_cv: dict = json.load(f)

    # ------------------------------------------------------------------
    # Step 1 — Retrieve similar past applications
    # ------------------------------------------------------------------

    def _retrieve(self, job: dict) -> list[dict]:
        query = " ".join([
            job.get("title", ""),
            job.get("job_description", ""),
            job.get("tech_stack", ""),
            job.get("domain", ""),
        ])
        similar = self.retriever.find_similar(query, top_k=self.top_k)
        print(f"[Pipeline] Retrieved {len(similar)} similar jobs.")
        for s in similar:
            print(f"  → {s.get('title')} @ {s.get('company')} (score: {s['_similarity']:.2f})")
        return similar

    def prepare_job(self, job: dict) -> dict:
        """Extract structured requirements while preserving supplied job metadata."""
        prepared = copy.deepcopy(job)
        if prepared.get("requirements") is not None:
            return prepared

        system_prompt, user_prompt = build_job_analysis_prompt(prepared)
        try:
            requirements = self.llm.complete_json(system_prompt, user_prompt)
            if not isinstance(requirements, dict):
                raise ValueError("Expected a JSON object")
            for key in ("domain", "seniority"):
                value = requirements.get(key, "")
                requirements[key] = value if isinstance(value, str) else ""
            for key in ("tech_stack", "required_skills", "responsibilities"):
                value = requirements.get(key, [])
                if isinstance(value, str):
                    value = [item.strip() for item in value.split(",") if item.strip()]
                requirements[key] = [str(item).strip() for item in value if str(item).strip()] if isinstance(value, list) else []
            prepared["requirements"] = requirements
            prepared["domain"] = prepared.get("domain") or requirements["domain"]
            prepared["seniority"] = prepared.get("seniority") or requirements["seniority"]
            prepared["tech_stack"] = prepared.get("tech_stack") or ", ".join(requirements["tech_stack"])
        except (ValueError, RuntimeError) as error:
            print(f"[Pipeline] Job requirement extraction failed ({error}); using the full description.")
            prepared["requirements"] = {}
        return prepared

    # ------------------------------------------------------------------
    # Step 2 — Adapt summary
    # ------------------------------------------------------------------

    def _adapt_summary(self, job: dict, similar: Optional[list[dict]]=None) -> str:
        print("[Pipeline] Adapting summary…")
        sys_p, usr_p = build_summary_prompt(job, self.base_cv["summary"])
        return self.llm.complete(sys_p, usr_p)

    # ------------------------------------------------------------------
    # Step 3 — Adapt experience bullets
    # ------------------------------------------------------------------

    def _adapt_experience(self, job: dict, similar: Optional[list[dict]]=None) -> list[dict]:
        adapted_experience = []
        for role in self.base_cv["experience"]:
            print(f"[Pipeline] Adapting bullets for: {role['title']} @ {role['company']}")
            sys_p, usr_p = build_bullets_prompt(job, role, similar)
            raw = self.llm.complete(sys_p, usr_p)
            bullets = _parse_bullets(raw)
            if not bullets:
                bullets = role["bullets"]  # fallback to original
            adapted_role = copy.deepcopy(role)
            adapted_role["bullets"] = bullets
            adapted_experience.append(adapted_role)
        return adapted_experience

    # ------------------------------------------------------------------
    # Step 4 — Reorder skills
    # ------------------------------------------------------------------

    def _adapt_skills(self, job: dict, similar: Optional[list[dict]]=None) -> dict:
        print("[Pipeline] Adapting skills…")
        sys_p, usr_p = build_skills_prompt(job, self.base_cv["skills"], similar)
        try:
            adapted = self.llm.complete_json(sys_p, usr_p)
            # Normalise: values should be lists
            result = {}
            for k, v in adapted.items():
                if isinstance(v, list):
                    result[k] = v
                elif isinstance(v, str):
                    result[k] = [s.strip() for s in v.split(",") if s.strip()]
                else:
                    result[k] = self.base_cv["skills"].get(k, [])
            return result
        except (ValueError, KeyError) as e:
            print(f"[Pipeline] Skills JSON parse failed ({e}), using original.")
            return self.base_cv["skills"]

    # ------------------------------------------------------------------
    # Step 5 — Select relevant projects
    # ------------------------------------------------------------------

    def _select_projects(self, job: dict, similar: Optional[list[dict]]=None) -> list[dict]:
        print("[Pipeline] Selecting projects…")
        sys_p, usr_p = build_project_selection_prompt(job, self.base_cv["projects"], similar)
        try:
            selected_ids: list[str] = self.llm.complete_json(sys_p, usr_p)
            if not isinstance(selected_ids, list):
                raise ValueError("Expected a JSON array")
            id_set = set(selected_ids)
            selected = [p for p in self.base_cv["projects"] if p["id"] in id_set]
            if not selected:
                selected = self.base_cv["projects"][:2]
        except (ValueError, Exception) as e:
            print(f"[Pipeline] Project selection failed ({e}), using first 2.")
            selected = self.base_cv["projects"][:2]
        return selected

    # ------------------------------------------------------------------
    # Step 6 — Assemble adapted CV dict
    # ------------------------------------------------------------------

    def _assemble(
        self,
        job: dict,
        summary: str,
        experience: list[dict],
        skills: dict,
        projects: list[dict],
    ) -> dict:
        return {
            "personal": copy.deepcopy(self.base_cv["personal"]),
            "summary": summary,
            "experience": experience,
            "education": copy.deepcopy(self.base_cv["education"]),
            "projects": projects,
            "skills": skills,
            "_meta": {
                "target_company": job.get("company", ""),
                "target_title": job.get("title", ""),
                "generated_date": str(date.today()),
            },
        }

    # ------------------------------------------------------------------
    # Step 7 — Quality check + optional refinement loop
    # ------------------------------------------------------------------

    def _quality_check(self, job: dict, cv: dict) -> tuple[dict, dict]:
        """
        Returns (final_cv, quality_scores).
        Runs up to MAX_REFINEMENT_ITERATIONS if quality is below threshold.
        """
        # Build a plain-text snapshot for the LLM to evaluate
        def cv_to_text(c: dict) -> str:
            lines = [c["summary"]]
            for role in c["experience"]:
                lines.append(f"{role['title']} at {role['company']}")
                lines.extend(f"  • {b}" for b in role["bullets"])
            return "\n".join(lines)

        current_cv = cv
        scores: dict = {}

        for iteration in range(MAX_REFINEMENT_ITERATIONS + 1):
            cv_text = cv_to_text(current_cv)
            sys_p, usr_p = build_quality_check_prompt(job, cv_text)
            try:
                scores = self.llm.complete_json(sys_p, usr_p)
            except ValueError as e:
                print(f"[Pipeline] Quality check JSON failed ({e}), skipping.")
                return current_cv, {}

            avg = _avg_quality(scores)
            print(
                f"[Pipeline] Quality check (iteration {iteration}): "
                f"avg={avg:.1f} | keyword={scores.get('keyword_score')} "
                f"tone={scores.get('tone_score')} integrity={scores.get('integrity_score')}"
            )

            if avg >= QUALITY_THRESHOLD or iteration == MAX_REFINEMENT_ITERATIONS:
                break

            suggestions = scores.get("improvement_suggestions", [])
            if not suggestions:
                break

            print(f"[Pipeline] Below threshold — refining summary based on: {suggestions}")
            refinement_prompt = (
                f"The current summary needs improvement.\n"
                f"Suggestions: {'; '.join(suggestions)}\n\n"
                f"Original summary:\n{current_cv['summary']}\n\n"
                f"Rewrite the summary incorporating these improvements. Return only the summary text."
            )
            from prompts import SYSTEM_PROMPT
            new_summary = self.llm.complete(SYSTEM_PROMPT, refinement_prompt)
            current_cv = copy.deepcopy(current_cv)
            current_cv["summary"] = new_summary

        return current_cv, scores

    # ------------------------------------------------------------------
    # Main entry point
    # ------------------------------------------------------------------

    def run(self, job: dict, save_to_csv: bool = True) -> Path:
        """
        Run the full pipeline for a job posting dict.
        Returns the path to the generated HTML file.

        Parameters
        ----------
        job : dict with keys matching the CSV columns
              Required: company, title, job_description
        save_to_csv : whether to record this job in jobs.csv
        """
        job = self.prepare_job(job)

        print(f"\n{'='*60}")
        print(f"[Pipeline] Starting adaptation for: {job.get('title')} @ {job.get('company')}")
        print(f"{'='*60}")

        # 1. Retrieve
        # similar = self._retrieve(job)

        # 2–5. Adapt each section
        summary = self._adapt_summary(job)
        experience = self._adapt_experience(job)
        skills = self._adapt_skills(job)
        projects = self._select_projects(job)

        # 6. Assemble
        adapted_cv = self._assemble(job, summary, experience, skills, projects)

        # 7. Quality check
        adapted_cv, quality_scores = self._quality_check(job, adapted_cv)
        adapted_cv["_meta"]["quality_scores"] = quality_scores

        # 8. Render HTML
        slug = re.sub(r"[^a-z0-9]+", "_", f"{job.get('company','')}_{job.get('title','')}".lower())
        output_path = self.output_dir / f"cv_{slug}.html"
        render_cv(adapted_cv, output_path)
        print(f"\n[Pipeline] ✓ CV written to: {output_path}")

        # 9. Persist to CSV
        if save_to_csv:
            job_entry = {
                "company": job.get("company", ""),
                "title": job.get("title", ""),
                "location": job.get("location", ""),
                "job_description": job.get("job_description", ""),
                "company_description": job.get("company_description", ""),
                "tech_stack": job.get("tech_stack", ""),
                "domain": job.get("domain", ""),
                "seniority": job.get("seniority", ""),
                "adapted_cv_path": str(output_path),
                "date_added": str(date.today()),
            }
            print(job_entry)
            self.retriever.add_entry(job_entry)
            print(f"[Pipeline] ✓ Job saved to CSV (id: {job_entry.get('id')})")

        return output_path