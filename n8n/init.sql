CREATE TABLE IF NOT EXISTS job_sources (
    id BIGSERIAL PRIMARY KEY,
    platform TEXT NOT NULL CHECK (platform IN ('linkedin', 'welcome_to_the_jungle', 'indeed', 'other')),
    name TEXT NOT NULL,
    source_url TEXT NOT NULL,
    enabled BOOLEAN NOT NULL DEFAULT TRUE,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    UNIQUE (platform, source_url)
);

CREATE TABLE IF NOT EXISTS job_applications (
    id BIGSERIAL PRIMARY KEY,
    source_id BIGINT REFERENCES job_sources(id) ON DELETE SET NULL,
    company TEXT NOT NULL DEFAULT '',
    title TEXT NOT NULL,
    location TEXT NOT NULL DEFAULT '',
    source_platform TEXT NOT NULL DEFAULT 'other',
    description TEXT NOT NULL DEFAULT '',
    description_file_path TEXT NOT NULL DEFAULT '',
    extracted_requirements JSONB NOT NULL DEFAULT '{}'::jsonb,
    processing_error TEXT,
    job_url TEXT UNIQUE,
    adapted_cv_path TEXT NOT NULL DEFAULT '',
    status TEXT NOT NULL DEFAULT 'discovered'
        CHECK (status IN ('discovered', 'saved', 'preparing', 'applied', 'interviewing', 'rejected', 'offer', 'withdrawn')),
    discovered_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    applied_at TIMESTAMPTZ,
    last_update_at TIMESTAMPTZ,
    next_follow_up_at TIMESTAMPTZ,
    status_updated_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    rejection_reason TEXT,
    notes TEXT NOT NULL DEFAULT ''
);

ALTER TABLE job_applications ADD COLUMN IF NOT EXISTS source_platform TEXT NOT NULL DEFAULT 'other';
ALTER TABLE job_applications ADD COLUMN IF NOT EXISTS description_file_path TEXT NOT NULL DEFAULT '';
ALTER TABLE job_applications ADD COLUMN IF NOT EXISTS extracted_requirements JSONB NOT NULL DEFAULT '{}'::jsonb;
ALTER TABLE job_applications ADD COLUMN IF NOT EXISTS processing_error TEXT;
ALTER TABLE job_applications ADD COLUMN IF NOT EXISTS adaptation_notes TEXT NOT NULL DEFAULT '';

CREATE TABLE IF NOT EXISTS job_searches (
    id BIGSERIAL PRIMARY KEY,
    platform TEXT NOT NULL CHECK (platform IN ('linkedin', 'welcome_to_the_jungle', 'indeed')),
    keywords TEXT NOT NULL,
    location TEXT NOT NULL DEFAULT '',
    enabled BOOLEAN NOT NULL DEFAULT TRUE,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE TABLE IF NOT EXISTS application_interviews (
    id BIGSERIAL PRIMARY KEY,
    application_id BIGINT NOT NULL REFERENCES job_applications(id) ON DELETE CASCADE,
    round_name TEXT NOT NULL DEFAULT '',
    scheduled_at TIMESTAMPTZ,
    completed_at TIMESTAMPTZ,
    outcome TEXT NOT NULL DEFAULT '',
    annotation TEXT NOT NULL DEFAULT '',
    created_at TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE TABLE IF NOT EXISTS application_status_events (
    id BIGSERIAL PRIMARY KEY,
    application_id BIGINT NOT NULL REFERENCES job_applications(id) ON DELETE CASCADE,
    previous_status TEXT,
    new_status TEXT NOT NULL,
    changed_at TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE TABLE IF NOT EXISTS application_settings (
    key TEXT PRIMARY KEY,
    value TEXT NOT NULL
);

INSERT INTO application_settings (key, value)
VALUES ('reject_after_days_without_interview', '30')
ON CONFLICT (key) DO NOTHING;

CREATE OR REPLACE FUNCTION record_application_status_change()
RETURNS TRIGGER AS $$
BEGIN
    IF TG_OP = 'INSERT' OR OLD.status IS DISTINCT FROM NEW.status THEN
        INSERT INTO application_status_events (application_id, previous_status, new_status)
        VALUES (NEW.id, CASE WHEN TG_OP = 'INSERT' THEN NULL ELSE OLD.status END, NEW.status);
    END IF;
    RETURN NEW;
END;
$$ LANGUAGE plpgsql;

CREATE OR REPLACE FUNCTION set_application_status_timestamps()
RETURNS TRIGGER AS $$
BEGIN
    IF TG_OP = 'INSERT' OR OLD.status IS DISTINCT FROM NEW.status THEN
        NEW.status_updated_at = now();
        NEW.last_update_at = now();
        IF NEW.status = 'applied' AND NEW.applied_at IS NULL THEN
            NEW.applied_at = now();
        END IF;
    END IF;
    RETURN NEW;
END;
$$ LANGUAGE plpgsql;

DROP TRIGGER IF EXISTS job_application_status_timestamps ON job_applications;
CREATE TRIGGER job_application_status_timestamps
BEFORE INSERT OR UPDATE OF status ON job_applications
FOR EACH ROW EXECUTE FUNCTION set_application_status_timestamps();

DROP TRIGGER IF EXISTS job_application_status_insert ON job_applications;
CREATE TRIGGER job_application_status_insert
AFTER INSERT ON job_applications
FOR EACH ROW EXECUTE FUNCTION record_application_status_change();

DROP TRIGGER IF EXISTS job_application_status_update ON job_applications;
CREATE TRIGGER job_application_status_update
AFTER UPDATE OF status ON job_applications
FOR EACH ROW EXECUTE FUNCTION record_application_status_change();

CREATE OR REPLACE VIEW application_interview_counts AS
SELECT
    application.id AS application_id,
    COUNT(interview.id)::INTEGER AS interview_count
FROM job_applications AS application
LEFT JOIN application_interviews AS interview ON interview.application_id = application.id
GROUP BY application.id;