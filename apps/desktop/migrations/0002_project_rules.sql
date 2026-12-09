CREATE TABLE project_rule (
    id CHAR(32) DEFAULT (gen_random_uuid()) NOT NULL PRIMARY KEY,
    product_id CHAR(32) NOT NULL REFERENCES product (id) ON DELETE CASCADE,
    source_task_id CHAR(32) REFERENCES task (id) ON DELETE SET NULL,
    created_by_id CHAR(32) REFERENCES member (id) ON DELETE SET NULL,
    text TEXT NOT NULL,
    source_url VARCHAR(2083),
    is_archived BOOLEAN NOT NULL,
    created_at DATETIME DEFAULT CURRENT_TIMESTAMP NOT NULL,
    updated_at DATETIME DEFAULT CURRENT_TIMESTAMP NOT NULL
);
CREATE INDEX ix_project_rule_product_id ON project_rule (product_id);
