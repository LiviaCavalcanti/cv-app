"""
renderer.py
Converts the adapted CV data structure into a polished, print-ready HTML file.
Design: Editorial / architectural — high contrast, precise typography, clean grid.
"""

from __future__ import annotations

import html
from pathlib import Path
from typing import Any


def _e(text: Any) -> str:
    """HTML-escape and stringify."""
    return html.escape(str(text or ""))


def _skills_html(skills: dict) -> str:
    section_labels = {
        "ai_ml": "AI / ML",
        "data_engineering": "Data Engineering",
        "cloud_infra": "Cloud & Infra",
        "languages_tools": "Languages & Tools",
    }
    rows = []
    for key, items in skills.items():
        label = section_labels.get(key, key.replace("_", " ").title())
        if isinstance(items, list):
            items_str = " · ".join(_e(i) for i in items)
        else:
            items_str = _e(items)
        rows.append(f"""
            <div class="skill-row">
              <span class="skill-label">{_e(label)}</span>
              <span class="skill-items">{items_str}</span>
            </div>""")
    return "\n".join(rows)


def _experience_html(experience: list[dict]) -> str:
    blocks = []
    for role in experience:
        bullets_html = "\n".join(
            f'<li>{_e(b)}</li>' for b in role.get("bullets", [])
        )
        blocks.append(f"""
        <div class="role">
          <div class="role-header">
            <div class="role-left">
              <div class="role-title">{_e(role.get('title',''))}</div>
              <div class="role-company">{_e(role.get('company',''))}</div>
            </div>
            <div class="role-right">
              <div class="role-period">{_e(role.get('period',''))}</div>
              <div class="role-location">{_e(role.get('location',''))}</div>
            </div>
          </div>
          <ul class="bullets">{bullets_html}</ul>
        </div>""")
    return "\n".join(blocks)


def _education_html(education: list[dict]) -> str:
    blocks = []
    for edu in education:
        notes = f'<div class="edu-notes">{_e(edu.get("notes",""))}</div>' if edu.get("notes") else ""
        blocks.append(f"""
        <div class="edu-entry">
          <div class="role-header">
            <div class="role-left">
              <div class="role-title">{_e(edu.get('degree',''))}</div>
              <div class="role-company">{_e(edu.get('institution',''))}</div>
            </div>
            <div class="role-right">
              <div class="role-period">{_e(edu.get('period',''))}</div>
            </div>
          </div>
          {notes}
        </div>""")
    return "\n".join(blocks)


def _projects_html(projects: list[dict]) -> str:
    blocks = []
    for p in projects:
        tech_tags = " ".join(
            f'<span class="tech-tag">{_e(t)}</span>' for t in p.get("tech", [])
        )
        blocks.append(f"""
        <div class="project">
          <div class="project-name">{_e(p.get('name',''))}</div>
          <div class="project-desc">{_e(p.get('description',''))}</div>
          <div class="tech-tags">{tech_tags}</div>
        </div>""")
    return "\n".join(blocks)


# ---------------------------------------------------------------------------
# Main render function
# ---------------------------------------------------------------------------

def render_cv(cv: dict, output_path: str | Path) -> None:
    """Write the adapted CV dict to an HTML file at output_path."""
    p = cv["personal"]
    meta = cv.get("_meta", {})

    contact_items = []
    if p.get("email"):
        contact_items.append(f'<a href="mailto:{_e(p["email"])}">{_e(p["email"])}</a>')
    if p.get("linkedin"):
        contact_items.append(f'<a href="https://{_e(p["linkedin"])}" target="_blank">{_e(p["linkedin"])}</a>')
    if p.get("github"):
        contact_items.append(f'<a href="https://{_e(p["github"])}" target="_blank">{_e(p["github"])}</a>')
    if p.get("location"):
        contact_items.append(_e(p["location"]))
    contact_html = " <span class='dot'>·</span> ".join(contact_items)

    languages_html = ""
    if p.get("languages"):
        langs = " · ".join(_e(l) for l in p["languages"])
        languages_html = f'<div class="lang-line">{langs}</div>'

    target_note = ""
    if meta.get("target_company"):
        target_note = (
            f'<div class="target-note">Adapted for <strong>{_e(meta["target_company"])}</strong>'
            f' — {_e(meta["target_title"])} · {_e(meta.get("generated_date",""))}</div>'
        )

    html_out = f"""<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="UTF-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1.0" />
  <title>{_e(p.get('name',''))} — CV</title>
  <link href="https://fonts.googleapis.com/css2?family=Cormorant+Garamond:wght@400;500;600&family=DM+Mono:wght@400;500&family=DM+Sans:wght@300;400;500&display=swap" rel="stylesheet" />
  <style>
    *, *::before, *::after {{ box-sizing: border-box; margin: 0; padding: 0; }}

    :root {{
      --ink: #111111;
      --ink-2: #3a3a3a;
      --ink-3: #707070;
      --rule: #d8d2c8;
      --accent: #8b2635;
      --bg: #f8f5f0;
      --paper: #ffffff;
      --mono: 'DM Mono', monospace;
      --serif: 'Cormorant Garamond', Georgia, serif;
      --sans: 'DM Sans', system-ui, sans-serif;
    }}

    html {{ background: var(--bg); }}

    body {{
      font-family: var(--sans);
      color: var(--ink);
      background: var(--bg);
      min-height: 100vh;
      padding: 2rem 1rem;
    }}

    .cv-wrap {{
      max-width: 860px;
      margin: 0 auto;
      background: var(--paper);
      box-shadow: 0 2px 40px rgba(0,0,0,0.09);
    }}

    /* ── Header ── */
    .cv-header {{
      padding: 3.5rem 3.5rem 2.5rem;
      border-bottom: 2px solid var(--ink);
    }}

    .name {{
      font-family: var(--serif);
      font-size: 3.4rem;
      font-weight: 600;
      letter-spacing: -0.5px;
      line-height: 1;
      color: var(--ink);
    }}

    .title-line {{
      font-family: var(--mono);
      font-size: 0.72rem;
      letter-spacing: 0.18em;
      text-transform: uppercase;
      color: var(--accent);
      margin-top: 0.55rem;
    }}

    .contact-line {{
      margin-top: 1rem;
      font-size: 0.82rem;
      color: var(--ink-2);
      line-height: 1.8;
    }}
    .contact-line a {{
      color: var(--ink-2);
      text-decoration: none;
      border-bottom: 1px solid var(--rule);
    }}
    .contact-line a:hover {{ color: var(--accent); border-color: var(--accent); }}
    .dot {{ color: var(--rule); }}

    .lang-line {{
      margin-top: 0.4rem;
      font-size: 0.78rem;
      color: var(--ink-3);
      font-family: var(--mono);
    }}

    .target-note {{
      margin-top: 1.2rem;
      font-size: 0.72rem;
      color: var(--ink-3);
      font-family: var(--mono);
      background: #f4ede3;
      display: inline-block;
      padding: 0.3rem 0.6rem;
    }}

    /* ── Body layout ── */
    .cv-body {{
      display: grid;
      grid-template-columns: 1fr 260px;
      min-height: 0;
    }}

    .main-col {{
      padding: 2.5rem 3.5rem 3rem 3.5rem;
      border-right: 1px solid var(--rule);
    }}

    .side-col {{
      padding: 2.5rem 2rem 3rem;
    }}

    /* ── Section ── */
    .section {{ margin-bottom: 2.5rem; }}

    .section-title {{
      font-family: var(--mono);
      font-size: 0.65rem;
      letter-spacing: 0.2em;
      text-transform: uppercase;
      color: var(--accent);
      margin-bottom: 1.1rem;
      padding-bottom: 0.4rem;
      border-bottom: 1px solid var(--rule);
    }}

    /* ── Summary ── */
    .summary {{
      font-size: 0.92rem;
      line-height: 1.75;
      color: var(--ink-2);
    }}

    /* ── Role ── */
    .role {{ margin-bottom: 1.8rem; }}
    .role:last-child {{ margin-bottom: 0; }}

    .role-header {{
      display: flex;
      justify-content: space-between;
      align-items: flex-start;
      gap: 1rem;
      margin-bottom: 0.6rem;
    }}

    .role-title {{
      font-weight: 500;
      font-size: 0.95rem;
      color: var(--ink);
    }}

    .role-company {{
      font-family: var(--serif);
      font-size: 1.05rem;
      color: var(--ink-2);
      margin-top: 0.1rem;
    }}

    .role-right {{
      text-align: right;
      flex-shrink: 0;
    }}

    .role-period {{
      font-family: var(--mono);
      font-size: 0.7rem;
      color: var(--ink-3);
      letter-spacing: 0.04em;
    }}

    .role-location {{
      font-size: 0.75rem;
      color: var(--ink-3);
      margin-top: 0.15rem;
    }}

    .bullets {{
      list-style: none;
      padding-left: 0;
    }}

    .bullets li {{
      font-size: 0.84rem;
      line-height: 1.7;
      color: var(--ink-2);
      padding-left: 1.1rem;
      position: relative;
      margin-bottom: 0.2rem;
    }}

    .bullets li::before {{
      content: "→";
      position: absolute;
      left: 0;
      color: var(--rule);
      font-size: 0.75rem;
      top: 0.05rem;
    }}

    /* ── Education ── */
    .edu-entry {{ margin-bottom: 1.4rem; }}
    .edu-notes {{
      font-size: 0.78rem;
      color: var(--ink-3);
      margin-top: 0.3rem;
      font-style: italic;
    }}

    /* ── Sidebar: skills ── */
    .skill-row {{
      margin-bottom: 1rem;
    }}

    .skill-label {{
      display: block;
      font-family: var(--mono);
      font-size: 0.62rem;
      text-transform: uppercase;
      letter-spacing: 0.12em;
      color: var(--accent);
      margin-bottom: 0.3rem;
    }}

    .skill-items {{
      font-size: 0.8rem;
      line-height: 1.65;
      color: var(--ink-2);
    }}

    /* ── Projects ── */
    .project {{ margin-bottom: 1.4rem; }}

    .project-name {{
      font-weight: 500;
      font-size: 0.85rem;
      color: var(--ink);
      margin-bottom: 0.25rem;
    }}

    .project-desc {{
      font-size: 0.78rem;
      line-height: 1.6;
      color: var(--ink-3);
      margin-bottom: 0.4rem;
    }}

    .tech-tags {{ display: flex; flex-wrap: wrap; gap: 0.3rem; }}

    .tech-tag {{
      font-family: var(--mono);
      font-size: 0.62rem;
      color: var(--accent);
      background: #f4ede3;
      padding: 0.15rem 0.45rem;
      border-radius: 2px;
    }}

    /* ── Print ── */
    @media print {{
      body {{ background: white; padding: 0; }}
      .cv-wrap {{ box-shadow: none; }}
      .target-note {{ display: none; }}
    }}

    @media (max-width: 680px) {{
      .cv-body {{ grid-template-columns: 1fr; }}
      .main-col {{ border-right: none; border-bottom: 1px solid var(--rule); padding: 2rem 1.5rem; }}
      .side-col {{ padding: 1.5rem; }}
      .cv-header {{ padding: 2rem 1.5rem; }}
      .name {{ font-size: 2.4rem; }}
    }}
  </style>
</head>
<body>
  <div class="cv-wrap">

    <header class="cv-header">
      <div class="name">{_e(p.get('name',''))}</div>
      <div class="title-line">{_e(p.get('title',''))}</div>
      <div class="contact-line">{contact_html}</div>
      {languages_html}
      {target_note}
    </header>

    <div class="cv-body">
      <main class="main-col">

        <section class="section">
          <div class="section-title">Profile</div>
          <p class="summary">{_e(cv.get('summary',''))}</p>
        </section>

        <section class="section">
          <div class="section-title">Experience</div>
          {_experience_html(cv.get('experience', []))}
        </section>

        <section class="section">
          <div class="section-title">Education</div>
          {_education_html(cv.get('education', []))}
        </section>

      </main>

      <aside class="side-col">

        <section class="section">
          <div class="section-title">Skills</div>
          {_skills_html(cv.get('skills', {}))}
        </section>

        <section class="section">
          <div class="section-title">Projects</div>
          {_projects_html(cv.get('projects', []))}
        </section>

      </aside>
    </div>

  </div>
</body>
</html>"""

    Path(output_path).write_text(html_out, encoding="utf-8")