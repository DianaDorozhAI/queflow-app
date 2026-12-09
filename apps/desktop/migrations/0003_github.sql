CREATE TABLE github_connection (
    member_id CHAR(32) NOT NULL PRIMARY KEY REFERENCES member (id) ON DELETE CASCADE,
    github_id BIGINT NOT NULL,
    login VARCHAR(100) NOT NULL,
    encrypted_token TEXT NOT NULL,
    expires_at BIGINT,
    created_at DATETIME DEFAULT CURRENT_TIMESTAMP NOT NULL,
    updated_at DATETIME DEFAULT CURRENT_TIMESTAMP NOT NULL
);
CREATE TABLE task_github_branch (
    id CHAR(32) DEFAULT (gen_random_uuid()) NOT NULL PRIMARY KEY,
    task_id CHAR(32) NOT NULL REFERENCES task (id) ON DELETE CASCADE,
    repository VARCHAR(141) NOT NULL,
    base VARCHAR(255) NOT NULL,
    branch VARCHAR(255) NOT NULL,
    created_by VARCHAR(100) NOT NULL,
    pull_number INTEGER,
    pull_author VARCHAR(100),
    created_at DATETIME DEFAULT CURRENT_TIMESTAMP NOT NULL,
    updated_at DATETIME DEFAULT CURRENT_TIMESTAMP NOT NULL,
    CONSTRAINT uq_task_github_branch_repository UNIQUE (task_id, repository)
);
