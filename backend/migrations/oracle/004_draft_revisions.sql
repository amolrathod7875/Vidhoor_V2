ALTER TABLE vidhoor_user_drafts ADD (revision_id VARCHAR2(32));

CREATE TABLE vidhoor_draft_revisions (
    revision_id VARCHAR2(32) PRIMARY KEY,
    draft_id VARCHAR2(128) NOT NULL REFERENCES vidhoor_user_drafts(draft_id),
    user_id VARCHAR2(256) NOT NULL,
    title VARCHAR2(512),
    draft_content CLOB NOT NULL,
    created_at TIMESTAMP DEFAULT SYSTIMESTAMP NOT NULL
);

CREATE INDEX vidhoor_draft_revision_owner ON vidhoor_draft_revisions(user_id, draft_id);
