CREATE TABLE github_rule_delivery (
    id CHAR(32) PRIMARY KEY NOT NULL,
    branch_id CHAR(32) NOT NULL REFERENCES task_github_branch(id) ON DELETE CASCADE,
    action VARCHAR(12) NOT NULL,
    head VARCHAR(40) NOT NULL,
    base VARCHAR(40) NOT NULL,
    event_at DATETIME NOT NULL,
    state VARCHAR(12) NOT NULL,
    attempts INTEGER NOT NULL,
    next_run_at DATETIME NOT NULL,
    review JSON,
    created_at DATETIME DEFAULT CURRENT_TIMESTAMP NOT NULL,
    updated_at DATETIME DEFAULT CURRENT_TIMESTAMP NOT NULL
);
CREATE INDEX ix_github_rule_delivery_branch_id ON github_rule_delivery(branch_id);
CREATE INDEX ix_github_rule_delivery_next_run_at ON github_rule_delivery(next_run_at);
