CREATE TABLE context_document (
    id CHAR(32) PRIMARY KEY NOT NULL DEFAULT (gen_random_uuid()),
    product_id CHAR(32) NOT NULL REFERENCES product(id) ON DELETE CASCADE,
    filename VARCHAR(255) NOT NULL,
    mime VARCHAR(128) NOT NULL,
    size_bytes INTEGER NOT NULL,
    file_url VARCHAR(160) NOT NULL,
    tags JSON NOT NULL,
    use_for_ai BOOLEAN NOT NULL,
    created_at DATETIME DEFAULT CURRENT_TIMESTAMP NOT NULL,
    updated_at DATETIME DEFAULT CURRENT_TIMESTAMP NOT NULL
);
CREATE INDEX ix_context_document_product_id ON context_document(product_id);

ALTER TABLE project_rule ADD COLUMN source_document_id CHAR(32)
    REFERENCES context_document(id) ON DELETE SET NULL;
