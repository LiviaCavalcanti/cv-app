"""
main.py
CLI entry point for the CV adaptation pipeline.

Usage examples:
  # Interactive mode — paste a job description
  python main.py

  # Pass all fields via CLI flags
  python main.py \\
    --company "Mistral AI" \\
    --title "ML Engineer" \\
    --location "Paris, France" \\
    --domain "LLM/GenAI" \\
    --tech "Python,PyTorch,CUDA,MLflow" \\
    --jd "path/to/jd.txt" \\
    --model mistral

  # Generate a demo HTML using only the base CV (no LLM needed)
  python main.py --demo
"""

import argparse
import json
import sys
from pathlib import Path

# Allow running from this directory
sys.path.insert(0, str(Path(__file__).parent))

from pipeline import CVAdaptationPipeline
from renderer import render_cv
from read_posts import get_fields


BASE_DIR = Path(__file__).parent
BASE_CV = BASE_DIR / "data" / "base_cv.json"
JOBS_CSV = BASE_DIR / "data" / "jobs.csv"
OUTPUT_DIR = BASE_DIR / "output"


# ---------------------------------------------------------------------------
# Demo mode — renders the base CV straight to HTML without calling Ollama
# ---------------------------------------------------------------------------

def run_demo() -> None:
    import copy, json
    with open(BASE_CV, encoding="utf-8") as f:
        base = json.load(f)

    cv = {
        "personal": base["personal"],
        "summary": base["summary"],
        "experience": base["experience"],
        "education": base["education"],
        "projects": base["projects"][:2],
        "skills": base["skills"],
        "_meta": {
            "target_company": "Demo Company",
            "target_title": "AI/ML Engineer",
            "generated_date": "2025-01-01",
        },
    }
    out = OUTPUT_DIR / "cv_demo.html"
    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
    render_cv(cv, out)
    print(f"[Demo] ✓ Demo CV written to: {out}")


# ---------------------------------------------------------------------------
# Interactive mode
# ---------------------------------------------------------------------------

def interactive_job() -> dict:
    print("\n── CV Adaptation Pipeline ──\n")
    company = input("Company name: ").strip()
    title = input("Job title: ").strip()
    location = input("Location (e.g. Paris, France): ").strip()
    domain = input("Domain (e.g. LLM/GenAI, Data Engineering): ").strip()
    tech = input("Tech stack (comma-separated): ").strip()
    company_desc = input("Company description (1–2 sentences): ").strip()

    print("\nPaste the job description. Enter a blank line followed by END to finish:")
    lines = []
    while True:
        line = input()
        if line.strip() == "END":
            break
        lines.append(line)
    jd = "\n".join(lines)

    return {
        "company": company,
        "title": title,
        "location": location,
        "domain": domain,
        "tech_stack": tech,
        "company_description": company_desc,
        "job_description": jd,
        "seniority": "",
    }


# ---------------------------------------------------------------------------
# Main
# ---------------------------------------------------------------------------

def main() -> None:
    parser = argparse.ArgumentParser(description="Adapt your CV to a job posting using a local LLM.")
    parser.add_argument("--company", default="", help="Company name")
    parser.add_argument("--title", default="", help="Job title")
    parser.add_argument("--location", default="", help="Job location")
    parser.add_argument("--domain", default="", help="Domain / vertical")
    parser.add_argument("--tech", default="", help="Tech stack (comma-separated)")
    parser.add_argument("--jd", default="", help="Path to a .txt file with the job description")
    parser.add_argument("--company-desc", default="", help="Company description")
    parser.add_argument("--model", default="mistral", help="Ollama model tag (default: mistral)")
    parser.add_argument("--ollama-url", default="http://localhost:11434", help="Ollama server URL")
    parser.add_argument("--no-save", action="store_true", help="Don't save this job to the CSV")
    parser.add_argument("--demo", action="store_true", help="Render a demo HTML without calling the LLM")
    parser.add_argument("--pdf",default="", help="Render a demo HTML without calling the LLM")
    args = parser.parse_args()

    if args.demo:
        run_demo()
        return



    # Build job dict from CLI args or interactive prompt
    if args.company and args.title:
        jd_text = ""
        if args.jd:
            jd_text = Path(args.jd).read_text(encoding="utf-8")

        job = {
            "company": args.company,
            "title": args.title,
            "location": args.location,
            "domain": args.domain,
            "tech_stack": args.tech,
            "company_description": args.company_desc,
            "job_description": jd_text,
            "seniority": "",
        }
    elif args.pdf:
        company, post_name, extra_info, main_content = get_fields(args.pdf)
        job = {
            "company": company,
            "title": post_name,
            # "location": args.location,
            # "domain": args.domain,
            # "tech_stack": args.tech,
            "company_description": extra_info,
            "job_description": main_content,
            "seniority": "",
        }
    else:
        job = interactive_job()


    pipeline = CVAdaptationPipeline(
        base_cv_path=BASE_CV,
        jobs_csv_path=JOBS_CSV,
        output_dir=OUTPUT_DIR,
        model=args.model,
        ollama_url=args.ollama_url,
    )
    print(job)
    output_path = pipeline.run(job, save_to_csv=not args.no_save)
    print(f"\nOpen your CV: file://{output_path.resolve()}")


if __name__ == "__main__":
    main()