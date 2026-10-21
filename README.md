# Job application tracking

The selected-job workflow captures a job from the detail panel open in your browser, archives its description, extracts role requirements, and runs the existing CV adaptation pipeline. PostgreSQL tracks the application and n8n provides the capture and follow-up workflows.

## Start the services

Set `APPLICATIONS_DB_PASSWORD`, `N8N_ENCRYPTION_KEY`, and, if Ollama is not using its default, `OLLAMA_URL` in your shell or `.env`. The Ollama server must be reachable from Docker; on Linux the default is `http://host.docker.internal:11434`.

```sh
docker compose --profile applications up -d --build applications-db job-api n8n
```

Open the dashboard at <http://localhost:8001>. Open n8n at <http://localhost:5678> and complete its initial account setup. Import the workflow JSON files from `n8n/workflows/`. Activate **Capture and adapt selected job** to enable the local capture webhook. Activate the two follow-up workflows to report due follow-ups and reject applications without an interview. Those lifecycle checks run every three hours and compare against stored dates, so they catch up after the computer has been offline.

Use **Search targets** to save job keywords, location, and a board. The link opens the corresponding search at LinkedIn, Welcome to the Jungle, or Indeed. Application statuses, reminders, interview rounds/notes, and CV versions are managed from the application list. Open a role to edit its CV emphasis and regenerate the tailored CV; recorded interviews move an applied role into the interviewing stage.

## Capture a LinkedIn job

LinkedIn's search page is rendered using your signed-in browser session. A plain n8n HTTP request may return a sign-in wall or incomplete details, so the capture uses the job panel already open in your browser rather than trying to bypass LinkedIn access controls.

Create a browser bookmark whose URL is the full contents of `n8n/capture-linkedin-job.js`. If you already created the bookmark, replace its URL with the latest script copied from the dashboard. Open a LinkedIn job detail page, then click the bookmark. It reads the page title, company, location, and description, and posts them with the current URL to the local n8n webhook. The webhook calls the Python service, which stores the original text as `data/job_descriptions/<application-id>.txt`, records its path and extracted requirements in PostgreSQL, generates the tailored CV in `output/`, and updates the application row. LinkedIn tracking parameters are reduced to the stable job ID URL for deduplication.

The capture starts CV preparation; it does not submit an application or click LinkedIn's Apply button. Review the generated CV, submit the application yourself, then set the row status to `applied` and set `next_follow_up_at` in PostgreSQL.

## Tracking

The database is exposed to local SQL clients on port `5433` (database/user `applications`). Description references are in `job_applications.description_file_path`; extracted skills and responsibilities are in `extracted_requirements`. `application_interviews` stores interview annotations, `application_interview_counts` reports counts, and `application_status_events` records status changes. The rejection timeout defaults to 30 days:

```sql
UPDATE application_settings
SET value = '45'
WHERE key = 'reject_after_days_without_interview';
```

Only rows with status `applied` and no interview record are automatically rejected. Add an interview record and move the application to `interviewing` when an interview is scheduled.
