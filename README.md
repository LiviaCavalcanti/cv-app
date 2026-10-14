# Job application tracking

The existing CV generator remains unchanged. An optional n8n and PostgreSQL stack adds job-feed ingestion and application/interview tracking.

## Start the tracker

```sh
docker compose --profile applications up -d applications-db n8n
```

Open n8n at <http://localhost:5678> and complete its initial account setup. The tracker database is available to n8n at host `applications-db`, port `5432`, database `applications`, user `applications`, and password `local-applications-password` by default. Change `APPLICATIONS_DB_PASSWORD` before using this beyond a local development machine. The database is also exposed on host port `5433` for local SQL clients. Set `N8N_ENCRYPTION_KEY` to a stable, private value before using n8n beyond local development.

In n8n, create a PostgreSQL credential with those connection details. Import the JSON files from `n8n/workflows/`, assign the credential to each PostgreSQL node, and activate the workflows. Feed ingestion and follow-up reports run every three hours, as does the lifecycle workflow that moves applications with no interview record to `rejected` after the configured number of days. The follow-up workflow returns due applications in its execution results. Because the workflows query current feed contents and compare follow-up/application dates to the current time on each run, missed batches and overdue follow-ups are caught up after n8n or the computer has been offline.

## Configure sources and applications

Add RSS or other RSS-compatible alert feed URLs to `job_sources`; the initial workflow reads the configured URLs as feeds. LinkedIn, Welcome to the Jungle, and Indeed are represented by the `platform` values `linkedin`, `welcome_to_the_jungle`, and `indeed`. For example:

```sql
INSERT INTO job_sources (platform, name, source_url)
VALUES ('indeed', 'Indeed ML jobs', 'https://example.org/your-job-alert.rss');
```

The feed must expose job links in RSS fields (`title`, `link`, and optionally `creator`/`author`, `content`/`contentSnippet`, and `isoDate`/`pubDate`). Public job-search pages are not necessarily feeds and may require login or client-side rendering; use an alert feed or a permitted API/export URL rather than assuming the search-page URL can be scraped. New feed entries start in `discovered`; update status and `next_follow_up_at` in `job_applications` as you process them. Setting status to `applied` automatically records `applied_at`.

Record each interview in `application_interviews`, including its `annotation`. `application_interview_counts` gives the interview count for each application, and `application_status_events` preserves status changes. The rejection timeout defaults to 30 days and can be changed with:

```sql
UPDATE application_settings
SET value = '45'
WHERE key = 'reject_after_days_without_interview';
```

The status workflow only auto-rejects rows whose status is still `applied` and which have no interview record. Creating an interview record prevents that automatic rejection; move the application to `interviewing` as appropriate.
