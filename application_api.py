"""Local HTTP bridge and web application for job tracking and CV adaptation."""

from __future__ import annotations

import json
import mimetypes
import os
import re
import tempfile
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlencode, urlparse, urlunparse

from pipeline import CVAdaptationPipeline


BASE_DIR = Path(__file__).parent
BASE_CV = BASE_DIR / "data" / "base_cv.json"
JOBS_CSV = BASE_DIR / "data" / "jobs.csv"
OUTPUT_DIR = BASE_DIR / "output"
DESCRIPTION_DIR = BASE_DIR / "data" / "job_descriptions"
WEB_DIR = BASE_DIR / "web"
MAX_DESCRIPTION_LENGTH = 100_000
VALID_STATUSES = {"discovered", "saved", "preparing", "applied", "interviewing", "rejected", "offer", "withdrawn"}
VALID_PLATFORMS = {"linkedin", "welcome_to_the_jungle", "indeed"}


def _normalise_payload(payload: dict) -> dict:
    if not isinstance(payload, dict):
        raise ValueError("Request body must be a JSON object")
    job_url = str(payload.get("job_url", "")).strip()
    parsed_url = urlparse(job_url)
    if parsed_url.scheme not in {"http", "https"} or not parsed_url.netloc:
        raise ValueError("job_url must be an absolute HTTP(S) URL")

    if parsed_url.hostname and parsed_url.hostname.lower().endswith("linkedin.com"):
        job_id = parse_qs(parsed_url.query).get("currentJobId", [None])[0]
        if job_id and re.fullmatch(r"\d+", job_id):
            job_url = urlunparse(("https", "www.linkedin.com", f"/jobs/view/{job_id}/", "", "", ""))

    description = str(payload.get("job_description", "")).strip()
    if not description:
        raise ValueError("job_description is required; capture the full description from the open job page")
    if len(description) > MAX_DESCRIPTION_LENGTH:
        raise ValueError(f"job_description exceeds {MAX_DESCRIPTION_LENGTH} characters")
    title = str(payload.get("title", "")).strip()
    if not title:
        raise ValueError("title is required; make sure the job details are open before capture")

    platform = str(payload.get("source_platform", "linkedin")).strip().lower()
    if platform not in {*VALID_PLATFORMS, "other"}:
        platform = "other"
    return {
        "job_url": job_url,
        "source_platform": platform,
        "company": str(payload.get("company", "")).strip(),
        "title": title,
        "location": str(payload.get("location", "")).strip(),
        "job_description": description,
        "company_description": str(payload.get("company_description", "")).strip(),
        "tech_stack": str(payload.get("tech_stack", "")).strip(),
        "domain": str(payload.get("domain", "")).strip(),
        "seniority": str(payload.get("seniority", "")).strip(),
        "adaptation_notes": str(payload.get("adaptation_notes", "")).strip(),
    }


def _connect_database():
    import psycopg
    from psycopg.rows import dict_row

    return psycopg.connect(os.environ["APPLICATIONS_DATABASE_URL"], row_factory=dict_row)


def _ensure_columns() -> None:
    statements = (
        "ALTER TABLE job_applications ADD COLUMN IF NOT EXISTS source_platform TEXT NOT NULL DEFAULT 'other'",
        "ALTER TABLE job_applications ADD COLUMN IF NOT EXISTS description_file_path TEXT NOT NULL DEFAULT ''",
        "ALTER TABLE job_applications ADD COLUMN IF NOT EXISTS extracted_requirements JSONB NOT NULL DEFAULT '{}'::jsonb",
        "ALTER TABLE job_applications ADD COLUMN IF NOT EXISTS processing_error TEXT",
        "ALTER TABLE job_applications ADD COLUMN IF NOT EXISTS adaptation_notes TEXT NOT NULL DEFAULT ''",
        """CREATE TABLE IF NOT EXISTS job_searches (
               id BIGSERIAL PRIMARY KEY,
               platform TEXT NOT NULL CHECK (platform IN ('linkedin', 'welcome_to_the_jungle', 'indeed')),
               keywords TEXT NOT NULL,
               location TEXT NOT NULL DEFAULT '',
               enabled BOOLEAN NOT NULL DEFAULT TRUE,
               created_at TIMESTAMPTZ NOT NULL DEFAULT now()
           )""",
    )
    with _connect_database() as connection:
        for statement in statements:
            connection.execute(statement)


def _save_description(application_id: int, description: str) -> Path:
    DESCRIPTION_DIR.mkdir(parents=True, exist_ok=True)
    path = DESCRIPTION_DIR / f"{application_id}.txt"
    with tempfile.NamedTemporaryFile("w", encoding="utf-8", dir=DESCRIPTION_DIR, delete=False) as stream:
        stream.write(description)
        temporary_path = Path(stream.name)
    temporary_path.replace(path)
    return path


def process_job(payload: dict) -> dict:
    from psycopg.types.json import Jsonb

    job = _normalise_payload(payload)
    pipeline = CVAdaptationPipeline(
        base_cv_path=BASE_CV,
        jobs_csv_path=JOBS_CSV,
        output_dir=OUTPUT_DIR,
        model=os.environ.get("OLLAMA_MODEL", "mistral"),
        ollama_url=os.environ.get("OLLAMA_URL", "http://localhost:11434"),
    )

    with _connect_database() as connection:
        existing = connection.execute(
            "SELECT id, adapted_cv_path, status FROM job_applications WHERE job_url = %s",
            (job["job_url"],),
        ).fetchone()
        force = bool(payload.get("force", False))
        if existing and existing["adapted_cv_path"] and not force:
            return {
                "application_id": existing["id"],
                "status": existing["status"],
                "adapted_cv_path": existing["adapted_cv_path"],
                "already_processed": True,
            }
        is_regeneration = bool(existing and existing["adapted_cv_path"])

        row = connection.execute(
            """INSERT INTO job_applications
                   (source_platform, company, title, location, description, job_url,
                    status, processing_error, adaptation_notes)
               VALUES (%s, %s, %s, %s, %s, %s, 'preparing', NULL, %s)
               ON CONFLICT (job_url) DO UPDATE SET
                   source_platform = EXCLUDED.source_platform,
                   company = EXCLUDED.company,
                   title = EXCLUDED.title,
                   location = EXCLUDED.location,
                   description = EXCLUDED.description,
                   status = CASE WHEN job_applications.adapted_cv_path = '' THEN 'preparing' ELSE job_applications.status END,
                   processing_error = NULL,
                   adaptation_notes = EXCLUDED.adaptation_notes
               WHERE job_applications.adapted_cv_path = '' OR %s
               RETURNING id""",
            (
                job["source_platform"], job["company"], job["title"], job["location"],
                job["job_description"], job["job_url"], job["adaptation_notes"], force,
            ),
        ).fetchone()
        if row is None:
            existing = connection.execute(
                "SELECT id, adapted_cv_path, status FROM job_applications WHERE job_url = %s",
                (job["job_url"],),
            ).fetchone()
            return {
                "application_id": existing["id"],
                "status": existing["status"],
                "adapted_cv_path": existing["adapted_cv_path"],
                "already_processed": True,
            }

        application_id = row["id"]
        description_path = _save_description(application_id, job["job_description"])
        description_file_path = str(description_path.relative_to(BASE_DIR))
        connection.execute(
            "UPDATE job_applications SET description_file_path = %s WHERE id = %s",
            (description_file_path, application_id),
        )

    try:
        prepared_job = pipeline.prepare_job(job)
        output_path = pipeline.run(prepared_job, save_to_csv=not is_regeneration)
        requirements = prepared_job.get("requirements", {})
        with _connect_database() as connection:
            connection.execute(
                """UPDATE job_applications
                   SET status = CASE WHEN status = 'preparing' THEN 'saved' ELSE status END,
                       adapted_cv_path = %s, extracted_requirements = %s, processing_error = NULL
                   WHERE id = %s""",
                (str(output_path.relative_to(BASE_DIR)), Jsonb(requirements), application_id),
            )
        return {
            "application_id": application_id,
            "status": "saved",
            "description_file_path": description_file_path,
            "adapted_cv_path": str(output_path.relative_to(BASE_DIR)),
            "requirements": requirements,
        }
    except Exception as error:
        with _connect_database() as connection:
            connection.execute(
                "UPDATE job_applications SET status = %s, processing_error = %s WHERE id = %s",
                (existing["status"] if is_regeneration else "discovered", str(error)[:4000], application_id),
            )
        raise


def _search_url(platform: str, keywords: str, location: str) -> str:
    if platform == "indeed":
        return "https://www.indeed.com/jobs?" + urlencode({"q": keywords, "l": location})
    if platform == "welcome_to_the_jungle":
        return "https://www.welcometothejungle.com/en/jobs?" + urlencode({"query": keywords, "aroundQuery": location})
    return "https://www.linkedin.com/jobs/search/?" + urlencode({"keywords": keywords, "location": location})


def _get_job_detail(application_id: int) -> dict | None:
    with _connect_database() as connection:
        job = connection.execute(
            """SELECT application.*,
                      (SELECT COUNT(*)::INTEGER FROM application_interviews interview
                       WHERE interview.application_id = application.id) AS interview_count
               FROM job_applications application WHERE application.id = %s""",
            (application_id,),
        ).fetchone()
        if not job:
            return None
        interviews = connection.execute(
            """SELECT id, round_name, scheduled_at, completed_at, outcome, annotation, created_at
               FROM application_interviews WHERE application_id = %s
               ORDER BY COALESCE(scheduled_at, created_at) DESC""",
            (application_id,),
        ).fetchall()
    return {**job, "interviews": interviews}


class ApplicationHandler(BaseHTTPRequestHandler):
    def _respond(self, status: int, body: dict) -> None:
        data = json.dumps(
            body,
            ensure_ascii=False,
            default=lambda value: value.isoformat() if hasattr(value, "isoformat") else str(value),
        ).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(data)

    def _respond_file(self, path: Path) -> None:
        if not path.is_file():
            self._respond(404, {"error": "file not found"})
            return
        data = path.read_bytes()
        self.send_response(200)
        self.send_header("Content-Type", mimetypes.guess_type(path.name)[0] or "application/octet-stream")
        self.send_header("Content-Length", str(len(data)))
        self.send_header("X-Content-Type-Options", "nosniff")
        self.end_headers()
        self.wfile.write(data)

    def _read_payload(self) -> dict:
        content_length = int(self.headers.get("Content-Length", "0"))
        if content_length <= 0 or content_length > 1_000_000:
            raise ValueError("Request body is empty or too large")
        payload = json.loads(self.rfile.read(content_length))
        if not isinstance(payload, dict):
            raise ValueError("Request body must be a JSON object")
        return payload

    def do_GET(self) -> None:
        parsed = urlparse(self.path)
        path = parsed.path
        if path == "/health":
            try:
                with _connect_database() as connection:
                    connection.execute("SELECT 1")
                self._respond(200, {"status": "ok"})
            except Exception as error:
                self._respond(503, {"error": str(error)})
            return

        assets = {
            "/": (WEB_DIR / "index.html", "text/html; charset=utf-8"),
            "/app.js": (WEB_DIR / "app.js", "text/javascript; charset=utf-8"),
            "/styles.css": (WEB_DIR / "styles.css", "text/css; charset=utf-8"),
            "/capture-linkedin-job.js": (BASE_DIR / "n8n" / "capture-linkedin-job.js", "text/javascript; charset=utf-8"),
        }
        if path in assets:
            asset, content_type = assets[path]
            if not asset.is_file():
                self._respond(404, {"error": "web application asset not found"})
                return
            data = asset.read_bytes()
            self.send_response(200)
            self.send_header("Content-Type", content_type)
            self.send_header("Content-Length", str(len(data)))
            self.send_header("Cache-Control", "no-cache")
            self.end_headers()
            self.wfile.write(data)
            return

        if path == "/api/dashboard":
            with _connect_database() as connection:
                statuses = connection.execute(
                    "SELECT status, COUNT(*)::INTEGER AS count FROM job_applications GROUP BY status"
                ).fetchall()
                interview_count = connection.execute(
                    "SELECT COUNT(*)::INTEGER AS count FROM application_interviews"
                ).fetchone()["count"]
                due_count = connection.execute(
                    """SELECT COUNT(*)::INTEGER AS count FROM job_applications
                       WHERE status = 'applied' AND next_follow_up_at <= now()"""
                ).fetchone()["count"]
            counts = {status: 0 for status in VALID_STATUSES}
            counts.update({row["status"]: row["count"] for row in statuses})
            self._respond(200, {"counts": counts, "total": sum(counts.values()),
                                "interviews": interview_count, "due_followups": due_count})
            return

        if path == "/api/searches":
            with _connect_database() as connection:
                searches = connection.execute(
                    "SELECT id, platform, keywords, location, enabled, created_at FROM job_searches ORDER BY created_at DESC"
                ).fetchall()
            for search in searches:
                search["search_url"] = _search_url(search["platform"], search["keywords"], search["location"])
            self._respond(200, {"searches": searches})
            return

        if path == "/api/jobs":
            params = parse_qs(parsed.query)
            status = params.get("status", [""])[0]
            query = params.get("q", [""])[0].strip()
            if status and status not in VALID_STATUSES:
                self._respond(400, {"error": "invalid status filter"})
                return
            filters = []
            values = []
            if status:
                filters.append("application.status = %s")
                values.append(status)
            if query:
                filters.append("(application.company ILIKE %s OR application.title ILIKE %s OR application.location ILIKE %s)")
                values.extend([f"%{query}%"] * 3)
            where = f"WHERE {' AND '.join(filters)}" if filters else ""
            with _connect_database() as connection:
                jobs = connection.execute(
                    f"""SELECT application.id, application.company, application.title, application.location,
                              application.job_url, application.source_platform, application.status,
                              application.discovered_at, application.applied_at, application.next_follow_up_at,
                              application.adapted_cv_path, application.description_file_path,
                              application.processing_error,
                              (SELECT COUNT(*)::INTEGER FROM application_interviews interview
                               WHERE interview.application_id = application.id) AS interview_count
                       FROM job_applications application {where}
                       ORDER BY application.discovered_at DESC LIMIT 250""",
                    values,
                ).fetchall()
            self._respond(200, {"jobs": jobs})
            return

        job_match = re.fullmatch(r"/api/jobs/(\d+)", path)
        if job_match:
            job = _get_job_detail(int(job_match.group(1)))
            if job:
                self._respond(200, {"job": job})
            else:
                self._respond(404, {"error": "job not found"})
            return

        cv_match = re.fullmatch(r"/files/cv/([A-Za-z0-9_.-]+)", path)
        if cv_match:
            self._respond_file(OUTPUT_DIR / cv_match.group(1))
            return
        description_match = re.fullmatch(r"/files/descriptions/(\d+)", path)
        if description_match:
            self._respond_file(DESCRIPTION_DIR / f"{description_match.group(1)}.txt")
            return
        self._respond(404, {"error": "not found"})

    def do_POST(self) -> None:
        try:
            payload = self._read_payload()
            if self.path == "/jobs/process":
                self._respond(200, process_job(payload))
                return
            if self.path == "/api/searches":
                platform = str(payload.get("platform", "linkedin")).strip().lower()
                keywords = str(payload.get("keywords", "")).strip()
                location = str(payload.get("location", "")).strip()
                if platform not in VALID_PLATFORMS or not keywords:
                    raise ValueError("Choose a supported platform and enter search keywords")
                with _connect_database() as connection:
                    search = connection.execute(
                        """INSERT INTO job_searches (platform, keywords, location)
                           VALUES (%s, %s, %s)
                           RETURNING id, platform, keywords, location, enabled, created_at""",
                        (platform, keywords, location),
                    ).fetchone()
                search["search_url"] = _search_url(platform, keywords, location)
                self._respond(201, {"search": search})
                return

            interview_match = re.fullmatch(r"/api/jobs/(\d+)/interviews", self.path)
            if interview_match:
                application_id = int(interview_match.group(1))
                round_name = str(payload.get("round_name", "")).strip()
                if not round_name:
                    raise ValueError("Interview round is required")
                with _connect_database() as connection:
                    exists = connection.execute(
                        "SELECT id FROM job_applications WHERE id = %s", (application_id,)
                    ).fetchone()
                    if not exists:
                        self._respond(404, {"error": "job not found"})
                        return
                    connection.execute(
                        """INSERT INTO application_interviews
                               (application_id, round_name, scheduled_at, outcome, annotation)
                           VALUES (%s, %s, %s, %s, %s)""",
                        (application_id, round_name, payload.get("scheduled_at") or None,
                         str(payload.get("outcome", "")).strip(), str(payload.get("annotation", "")).strip()),
                    )
                    connection.execute(
                        "UPDATE job_applications SET status = 'interviewing' WHERE id = %s AND status = 'applied'",
                        (application_id,),
                    )
                self._respond(201, {"status": "recorded"})
                return

            adapt_match = re.fullmatch(r"/api/jobs/(\d+)/adapt", self.path)
            if adapt_match:
                job = _get_job_detail(int(adapt_match.group(1)))
                if job is None:
                    self._respond(404, {"error": "job not found"})
                    return
                job["job_description"] = job.pop("description")
                job["adaptation_notes"] = str(payload.get("adaptation_notes", "")).strip()
                job["force"] = True
                self._respond(200, process_job(job))
                return
            self._respond(404, {"error": "not found"})
        except (ValueError, json.JSONDecodeError) as error:
            self._respond(400, {"error": str(error)})
        except Exception as error:
            print(f"[Application API] Request failed: {error}")
            self._respond(500, {"error": "request failed", "detail": str(error)[:1000]})

    def do_PATCH(self) -> None:
        job_match = re.fullmatch(r"/api/jobs/(\d+)", urlparse(self.path).path)
        if not job_match:
            self._respond(404, {"error": "not found"})
            return
        try:
            payload = self._read_payload()
            updates = {}
            if "status" in payload:
                status = str(payload["status"])
                if status not in VALID_STATUSES:
                    raise ValueError("invalid application status")
                updates["status"] = status
            if "next_follow_up_at" in payload:
                updates["next_follow_up_at"] = payload["next_follow_up_at"] or None
            if "notes" in payload:
                updates["notes"] = str(payload["notes"])
            if not updates:
                raise ValueError("no editable fields supplied")
            assignments = ", ".join(f"{field} = %s" for field in updates)
            with _connect_database() as connection:
                job = connection.execute(
                    f"UPDATE job_applications SET {assignments} WHERE id = %s RETURNING id, status, next_follow_up_at, notes",
                    [*updates.values(), int(job_match.group(1))],
                ).fetchone()
            if job:
                self._respond(200, {"job": job})
            else:
                self._respond(404, {"error": "job not found"})
        except (ValueError, json.JSONDecodeError) as error:
            self._respond(400, {"error": str(error)})
        except Exception as error:
            self._respond(500, {"error": "update failed", "detail": str(error)[:1000]})

    def do_DELETE(self) -> None:
        search_match = re.fullmatch(r"/api/searches/(\d+)", urlparse(self.path).path)
        if not search_match:
            self._respond(404, {"error": "not found"})
            return
        try:
            with _connect_database() as connection:
                result = connection.execute(
                    "DELETE FROM job_searches WHERE id = %s RETURNING id", (int(search_match.group(1)),)
                ).fetchone()
            if result:
                self._respond(200, {"deleted": result["id"]})
            else:
                self._respond(404, {"error": "search not found"})
        except Exception as error:
            self._respond(500, {"error": "delete failed", "detail": str(error)[:1000]})

    def log_message(self, format: str, *args) -> None:
        print(f"[Application API] {self.address_string()} {format % args}")


def main() -> None:
    _ensure_columns()
    port = int(os.environ.get("PORT", "8001"))
    server = ThreadingHTTPServer(("0.0.0.0", port), ApplicationHandler)
    print(f"[Application API] Listening on port {port}")
    server.serve_forever()


if __name__ == "__main__":
    main()