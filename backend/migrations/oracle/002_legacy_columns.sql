ALTER TABLE vidhoor_chat_sessions ADD (pinned NUMBER(1) DEFAULT 0 NOT NULL);
ALTER TABLE vidhoor_chat_messages ADD (citations_json CLOB);
ALTER TABLE vidhoor_chat_messages ADD (overall_confidence NUMBER);
ALTER TABLE vidhoor_chat_messages ADD (follow_ups_json CLOB);
