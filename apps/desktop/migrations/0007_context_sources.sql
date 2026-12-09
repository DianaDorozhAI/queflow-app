ALTER TABLE project_rule ADD COLUMN source_attachment_id CHAR(32)
    REFERENCES attachment(id) ON DELETE SET NULL;

CREATE TABLE task_rule_link (
    task_id CHAR(32) NOT NULL REFERENCES task(id) ON DELETE CASCADE,
    rule_id CHAR(32) NOT NULL REFERENCES project_rule(id) ON DELETE CASCADE,
    PRIMARY KEY (task_id, rule_id)
);
