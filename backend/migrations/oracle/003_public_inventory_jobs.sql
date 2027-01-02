CREATE TABLE vidhoor_jobs (
    job_id VARCHAR2(32) PRIMARY KEY,
    owner_id VARCHAR2(256) NOT NULL,
    request_id VARCHAR2(128) NOT NULL,
    state VARCHAR2(16) NOT NULL,
    deadline NUMBER(14) NOT NULL,
    lease_token VARCHAR2(32),
    lease_until NUMBER(14),
    document_count NUMBER(14),
    CONSTRAINT vidhoor_jobs_owner_request UNIQUE (owner_id, request_id)
);

CREATE TABLE vidhoor_job_outbox (
    job_id VARCHAR2(32) PRIMARY KEY REFERENCES vidhoor_jobs(job_id),
    publish_after NUMBER(14) NOT NULL
);

CREATE INDEX vidhoor_job_outbox_due ON vidhoor_job_outbox(publish_after);
