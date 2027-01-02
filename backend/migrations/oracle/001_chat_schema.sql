CREATE TABLE vidhoor_chat_sessions (
	session_id VARCHAR2(128) PRIMARY KEY,
	user_id VARCHAR2(256) NOT NULL,
	title VARCHAR2(512),
	pinned NUMBER(1) DEFAULT 0 NOT NULL,
	created_at TIMESTAMP DEFAULT SYSTIMESTAMP,
	updated_at TIMESTAMP DEFAULT SYSTIMESTAMP
);

CREATE TABLE vidhoor_chat_messages (
	message_id NUMBER GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
	session_id VARCHAR2(128) NOT NULL,
	user_id VARCHAR2(256) NOT NULL,
	role VARCHAR2(32) NOT NULL,
	content CLOB NOT NULL,
	masked_entities CLOB,
	citations_json CLOB,
	follow_ups_json CLOB,
	overall_confidence NUMBER,
	created_at TIMESTAMP DEFAULT SYSTIMESTAMP,
	CONSTRAINT fk_vidhoor_chat_session
		FOREIGN KEY (session_id) REFERENCES vidhoor_chat_sessions(session_id)
);

CREATE INDEX idx_vidhoor_chat_sessions_user
ON vidhoor_chat_sessions(user_id, updated_at);

CREATE INDEX idx_vidhoor_chat_messages_session
ON vidhoor_chat_messages(session_id, created_at);

CREATE TABLE vidhoor_user_evidence (
	evidence_id VARCHAR2(128) PRIMARY KEY,
	user_id VARCHAR2(256) NOT NULL,
	session_id VARCHAR2(128),
	file_name VARCHAR2(512) NOT NULL,
	file_extension VARCHAR2(32),
	encryption_alg VARCHAR2(64),
	key_id VARCHAR2(256),
	iv_b64 CLOB,
	encrypted_payload_b64 CLOB,
	masked_summary CLOB,
	masked_analysis CLOB,
	created_at TIMESTAMP DEFAULT SYSTIMESTAMP,
	updated_at TIMESTAMP DEFAULT SYSTIMESTAMP
);

CREATE INDEX idx_vidhoor_user_evidence_user
ON vidhoor_user_evidence(user_id, created_at);

CREATE TABLE vidhoor_user_drafts (
	draft_id VARCHAR2(128) PRIMARY KEY,
	user_id VARCHAR2(256) NOT NULL,
	email_id VARCHAR2(320),
	session_id VARCHAR2(128),
	application_type VARCHAR2(64) NOT NULL,
	title VARCHAR2(512),
	draft_content CLOB NOT NULL,
	draft_meta_json CLOB,
	delivery_status VARCHAR2(64) DEFAULT 'generated' NOT NULL,
	last_delivery_error VARCHAR2(1000),
	emailed_at TIMESTAMP,
	created_at TIMESTAMP DEFAULT SYSTIMESTAMP,
	updated_at TIMESTAMP DEFAULT SYSTIMESTAMP
);

CREATE INDEX idx_vidhoor_user_drafts_user
ON vidhoor_user_drafts(user_id, created_at);

CREATE TABLE vidhoor_share_snapshots (
	token_hash VARCHAR2(64) PRIMARY KEY,
	owner_id VARCHAR2(256) NOT NULL,
	session_id VARCHAR2(128) NOT NULL,
	title VARCHAR2(512) NOT NULL,
	messages_json CLOB NOT NULL,
	expires_at NUMBER NOT NULL
);

CREATE INDEX idx_vidhoor_share_session
ON vidhoor_share_snapshots(session_id, owner_id);

CREATE TABLE vidhoor_user_feedback (
	feedback_id VARCHAR2(128) PRIMARY KEY,
	user_id VARCHAR2(256),
	user_email VARCHAR2(320),
	message CLOB NOT NULL,
	allow_follow_up NUMBER(1) DEFAULT 0 NOT NULL,
	page_url VARCHAR2(1000),
	user_agent VARCHAR2(2000),
	app_version VARCHAR2(64),
	context VARCHAR2(256),
	status VARCHAR2(32) DEFAULT 'new' NOT NULL,
	created_at TIMESTAMP DEFAULT SYSTIMESTAMP,
	updated_at TIMESTAMP DEFAULT SYSTIMESTAMP
);

CREATE INDEX idx_vidhoor_user_feedback_created
ON vidhoor_user_feedback(created_at);

CREATE INDEX idx_vidhoor_user_feedback_status
ON vidhoor_user_feedback(status, created_at);

CREATE INDEX idx_vidhoor_user_feedback_user
ON vidhoor_user_feedback(user_id, created_at);
