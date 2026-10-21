"""
prompts.py
Builds prompts for each CV section adaptation task.
Each prompt is self-contained: it includes the job context, similar examples,
the original section text, and clear instructions.
"""

from __future__ import annotations

import json
from typing import Any, Optional


# ---------------------------------------------------------------------------
# Section-level prompt builders
# ---------------------------------------------------------------------------

SYSTEM_PROMPT = """You are an expert CV writer specialising in tech roles in France and Germany.
Your task is to adapt a specific section of a CV to better match a target job posting.

Rules:
- Keep the factual content truthful. Do NOT invent technologies, metrics, or experiences.
- Match the vocabulary and emphasis of the job description.
- Write in the same language as the original section unless instructed otherwise.
- Be concise and impactful. Every word must earn its place.
- Return ONLY the adapted section content — no preamble, no explanation, no markdown fences.
- For bullet lists, return one bullet per line, each starting with "•".
"""


def build_job_analysis_prompt(job: dict) -> tuple[str, str]:
    """Extract role requirements from a saved job description as JSON."""
    system = """You analyse job descriptions for CV tailoring.
Extract only information explicitly stated or strongly implied by the posting.
Do not invent requirements. Return one valid JSON object, without markdown, with:
domain (string), seniority (string), tech_stack (array of strings),
required_skills (array of strings), responsibilities (array of strings)."""
    user = f"""Job title: {job.get('title', '')}
Company: {job.get('company', '')}
Job description:
{job.get('job_description', '')[:16000]}

Extract the role's domain, seniority, named technologies, required skills, and
main responsibilities. Use empty strings or arrays when the posting does not
provide the information."""
    return system, user


def _job_requirements(job: dict) -> str:
    requirements = job.get("requirements") or {}
    if not requirements:
        return ""
    lines = ["EXTRACTED JOB REQUIREMENTS:"]
    for key in ("domain", "seniority", "tech_stack", "required_skills", "responsibilities"):
        value = requirements.get(key)
        if value:
            formatted = ", ".join(value) if isinstance(value, list) else str(value)
            lines.append(f"{key.replace('_', ' ').title()}: {formatted}")
    return "\n".join(lines)


def _adaptation_notes(job: dict) -> str:
    notes = str(job.get("adaptation_notes", "")).strip()
    if not notes:
        return ""
    return f"USER'S CV EMPHASIS FOR THIS APPLICATION (follow only when truthful):\n{notes}"


def _similar_context(similar_jobs: list[dict], max_examples: int = 2) -> str:
    """Format similar past jobs as few-shot context."""
    if not similar_jobs:
        return ""

    lines = ["\n--- SIMILAR PAST APPLICATIONS (for reference) ---"]
    for i, job in enumerate(similar_jobs[:max_examples]):
        lines.append(
            f"\nExample {i+1}: {job.get('title','')} at {job.get('company','')} "
            f"(similarity: {job.get('_similarity', 0):.2f})"
        )
        lines.append(f"Tech stack: {job.get('tech_stack','')}")
        lines.append(f"Domain: {job.get('domain','')}")
        if job.get("adapted_cv_path"):
            lines.append("[This example has a stored adapted CV — prioritise its tone]")
    lines.append("--- END SIMILAR APPLICATIONS ---\n")
    return "\n".join(lines)


def build_summary_prompt(
    job: dict,
    original_summary: str,
    similar_jobs: Optional[list[dict]] = None,
) -> tuple[str, str]:
    """Returns (system_prompt, user_prompt) for the summary section."""
    # user = f"""TARGET JOB:
    #     Company: {job.get('company', '')}
    #     Title: {job.get('title', '')}
    #     Domain: {job.get('domain', '')}
    #     Tech Stack: {job.get('tech_stack', '')}
    #     Job Description (excerpt): {job.get('job_description', '')[:600]}
    #     Company Description: {job.get('company_description', '')}
    #     {_similar_context(similar_jobs)}
    #     ORIGINAL SUMMARY:
    #     {original_summary}
    # Rewrite the summary (3–4 sentences, first person) to align with this role.
    # Emphasise the most relevant experience and skills. Keep it punchy and specific."""
    user = f"""TARGET JOB:
        Company: {job.get('company', '')}
        Title: {job.get('title', '')}
        {_job_requirements(job)}
        {_adaptation_notes(job)}
        Job Description: {job.get('job_description', '')[:5000]}
        Company Description: {job.get('company_description', '')}
        ORIGINAL SUMMARY:
        {original_summary}

        Rewrite the summary (3–4 sentences, first person) to align with this role.
        Emphasise the most relevant experience and skills. Keep it punchy and specific."""
    return SYSTEM_PROMPT, user


def build_bullets_prompt(
    job: dict,
    role: dict,
    similar_jobs: Optional[list[dict]] = None,
) -> tuple[str, str]:
    """Returns (system_prompt, user_prompt) for a single experience entry's bullets."""
    original_bullets = "\n".join(f"• {b}" for b in role.get("bullets", []))
    user = f"""TARGET JOB:
Company: {job.get('company', '')}
Title: {job.get('title', '')}
Domain: {job.get('domain', '')}
Tech Stack: {job.get('tech_stack', '')}
{_job_requirements(job)}
{_adaptation_notes(job)}
Job Description: {job.get('job_description', '')[:4000]}
CV ROLE BEING ADAPTED:
{role.get('title', '')} at {role.get('company', '')} ({role.get('period', '')})

ORIGINAL BULLETS:
{original_bullets}

Rewrite these bullets to emphasise achievements and technologies most relevant to the target job.
Keep the same number of bullets. Each bullet must start with a strong action verb.
Return one bullet per line, each starting with "•"."""
    return SYSTEM_PROMPT, user


def build_skills_prompt(
    job: dict,
    skills: dict,
    similar_jobs: Optional[list[dict]] = None,
) -> tuple[str, str]:
    """Returns (system_prompt, user_prompt) for the skills section reordering."""
    skills_flat = json.dumps(skills, ensure_ascii=False, indent=2)
    user = f"""TARGET JOB:
Company: {job.get('company', '')}
Title: {job.get('title', '')}
Tech Stack: {job.get('tech_stack', '')}
Domain: {job.get('domain', '')}
{_job_requirements(job)}
{_adaptation_notes(job)}
CURRENT SKILLS (JSON):
{skills_flat}

Reorder and lightly emphasise skills that are most relevant to this job.
You may add up to 2 skills if they are genuinely implied by the candidate's experience.
Return a JSON object with the SAME top-level keys, values as comma-separated strings.
Return only valid JSON — no markdown, no explanation."""
    return SYSTEM_PROMPT, user


def build_project_selection_prompt(
    job: dict,
    projects: list[dict],
    similar_jobs: Optional[list[dict]] = None,
) -> tuple[str, str]:
    """Returns (system_prompt, user_prompt) to pick the 2 most relevant projects."""
    projects_text = "\n".join(
        f"[{p['id']}] {p['name']}: {p['description']} | Tech: {', '.join(p.get('tech', []))}"
        for p in projects
    )
    user = f"""TARGET JOB:
Company: {job.get('company', '')}
Title: {job.get('title', '')}
Tech Stack: {job.get('tech_stack', '')}
Domain: {job.get('domain', '')}
{_job_requirements(job)}
{_adaptation_notes(job)}
AVAILABLE PROJECTS:
{projects_text}

Select the 2 most relevant projects for this job application.
Return ONLY a JSON array of the selected project ids, e.g.: ["graph_rag", "cv_optimizer"]
No explanation, no markdown."""
    return SYSTEM_PROMPT, user


def build_quality_check_prompt(
    job: dict,
    adapted_cv_text: str,
) -> tuple[str, str]:
    """Returns (system_prompt, user_prompt) for the quality/refinement iteration."""
    user = f"""TARGET JOB:
Company: {job.get('company', '')}
Title: {job.get('title', '')}
Domain: {job.get('domain', '')}
Tech Stack: {job.get('tech_stack', '')}
{_job_requirements(job)}
{_adaptation_notes(job)}
Job Description: {job.get('job_description', '')}

ADAPTED CV (plain text):
{adapted_cv_text[:3000]}

Evaluate this adapted CV on:
1. Keyword alignment (0-10): Does it reflect the job's required tech and domain?
2. Tone (0-10): Is it appropriately assertive, specific, and professional?
3. Factual integrity (0-10): Are there any invented claims? (10 = none found)

Return ONLY a JSON object:
{{"keyword_score": <int>, "tone_score": <int>, "integrity_score": <int>, "improvement_suggestions": ["...", "..."]}}"""
    return SYSTEM_PROMPT, user