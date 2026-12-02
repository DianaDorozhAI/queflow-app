-- Queflow desktop 0.4.0 baseline. Changes belong in subsequent migrations.

CREATE TABLE agent_activity (
    id CHAR(32) DEFAULT (gen_random_uuid()) NOT NULL,
    session_id CHAR(32) NOT NULL,
    type VARCHAR(32) NOT NULL,
    body TEXT,
    created_at DATETIME DEFAULT CURRENT_TIMESTAMP NOT NULL,
    updated_at DATETIME DEFAULT CURRENT_TIMESTAMP NOT NULL,
    PRIMARY KEY (id),
    CONSTRAINT ck_agent_activity_type CHECK (type in ('thought', 'action', 'progress', 'elicitation', 'response', 'blocker', 'error')),
    FOREIGN KEY(session_id) REFERENCES agent_session (id) ON DELETE CASCADE
);

CREATE TABLE agent_session (
    id CHAR(32) DEFAULT (gen_random_uuid()) NOT NULL,
    task_id CHAR(32) NOT NULL,
    agent_id CHAR(32) NOT NULL,
    state VARCHAR(32) NOT NULL,
    created_at DATETIME DEFAULT CURRENT_TIMESTAMP NOT NULL,
    updated_at DATETIME DEFAULT CURRENT_TIMESTAMP NOT NULL,
    PRIMARY KEY (id),
    CONSTRAINT ck_agent_session_state CHECK (state in ('pending', 'active', 'awaiting_input', 'done', 'error', 'stale')),
    FOREIGN KEY(task_id) REFERENCES task (id) ON DELETE CASCADE,
    FOREIGN KEY(agent_id) REFERENCES member (id) ON DELETE CASCADE
);

CREATE TABLE ai_attempt (
    id CHAR(32) DEFAULT (gen_random_uuid()) NOT NULL,
    task_id CHAR(32) NOT NULL,
    owner_id CHAR(32) NOT NULL,
    number INTEGER NOT NULL,
    state VARCHAR(24) NOT NULL,
    snapshot JSON NOT NULL,
    draft TEXT,
    review JSON,
    feedback TEXT,
    error VARCHAR(48),
    lease_until DATETIME,
    created_at DATETIME DEFAULT CURRENT_TIMESTAMP NOT NULL,
    updated_at DATETIME DEFAULT CURRENT_TIMESTAMP NOT NULL,
    PRIMARY KEY (id),
    CONSTRAINT uq_ai_attempt_number UNIQUE (task_id, number),
    FOREIGN KEY(task_id) REFERENCES task (id) ON DELETE CASCADE,
    FOREIGN KEY(owner_id) REFERENCES member (id) ON DELETE CASCADE
);

CREATE TABLE ai_launch_template (
    id CHAR(32) DEFAULT (gen_random_uuid()) NOT NULL,
    owner_id CHAR(32) NOT NULL,
    name VARCHAR(120) NOT NULL,
    worker_id CHAR(32) NOT NULL,
    reviewer_id CHAR(32),
    created_at DATETIME DEFAULT CURRENT_TIMESTAMP NOT NULL,
    updated_at DATETIME DEFAULT CURRENT_TIMESTAMP NOT NULL,
    PRIMARY KEY (id),
    CONSTRAINT ck_ai_launch_template_distinct_agents CHECK (worker_id <> reviewer_id),
    FOREIGN KEY(owner_id) REFERENCES member (id) ON DELETE CASCADE,
    FOREIGN KEY(worker_id) REFERENCES managed_agent (agent_id) ON DELETE CASCADE,
    FOREIGN KEY(reviewer_id) REFERENCES managed_agent (agent_id) ON DELETE CASCADE
);

CREATE TABLE api_key (
    id CHAR(32) DEFAULT (gen_random_uuid()) NOT NULL,
    agent_id CHAR(32) NOT NULL,
    key_hash TEXT NOT NULL,
    prefix VARCHAR(12) NOT NULL,
    scopes JSON NOT NULL,
    is_active BOOLEAN NOT NULL,
    last_used_at DATETIME,
    rotated_at DATETIME,
    created_at DATETIME DEFAULT CURRENT_TIMESTAMP NOT NULL,
    updated_at DATETIME DEFAULT CURRENT_TIMESTAMP NOT NULL,
    PRIMARY KEY (id),
    FOREIGN KEY(agent_id) REFERENCES member (id) ON DELETE CASCADE,
    UNIQUE (key_hash)
);

CREATE TABLE attachment (
    id CHAR(32) DEFAULT (gen_random_uuid()) NOT NULL,
    task_id CHAR(32),
    comment_id CHAR(32),
    file_url TEXT NOT NULL,
    filename TEXT NOT NULL,
    mime VARCHAR(128),
    size_bytes BIGINT,
    uploaded_by CHAR(32),
    created_at DATETIME DEFAULT CURRENT_TIMESTAMP NOT NULL,
    updated_at DATETIME DEFAULT CURRENT_TIMESTAMP NOT NULL,
    PRIMARY KEY (id),
    CONSTRAINT ck_attachment_one_parent CHECK ((CASE WHEN task_id IS NULL THEN 0 ELSE 1 END) + (CASE WHEN comment_id IS NULL THEN 0 ELSE 1 END) = 1),
    FOREIGN KEY(task_id) REFERENCES task (id) ON DELETE CASCADE,
    FOREIGN KEY(comment_id) REFERENCES comment (id) ON DELETE CASCADE,
    FOREIGN KEY(uploaded_by) REFERENCES member (id) ON DELETE SET NULL
);

CREATE TABLE comment (
    id CHAR(32) DEFAULT (gen_random_uuid()) NOT NULL,
    task_id CHAR(32) NOT NULL,
    author_id CHAR(32),
    body TEXT NOT NULL,
    created_at DATETIME DEFAULT CURRENT_TIMESTAMP NOT NULL,
    updated_at DATETIME DEFAULT CURRENT_TIMESTAMP NOT NULL,
    PRIMARY KEY (id),
    FOREIGN KEY(task_id) REFERENCES task (id) ON DELETE CASCADE,
    FOREIGN KEY(author_id) REFERENCES member (id) ON DELETE SET NULL
);

CREATE TABLE company (
    id CHAR(32) DEFAULT (gen_random_uuid()) NOT NULL,
    workspace_id CHAR(32) NOT NULL,
    name TEXT NOT NULL,
    domain TEXT,
    notes TEXT,
    is_deleted BOOLEAN NOT NULL,
    created_at DATETIME DEFAULT CURRENT_TIMESTAMP NOT NULL,
    updated_at DATETIME DEFAULT CURRENT_TIMESTAMP NOT NULL,
    PRIMARY KEY (id),
    FOREIGN KEY(workspace_id) REFERENCES workspace (id) ON DELETE CASCADE
);

CREATE TABLE contact (
    id CHAR(32) DEFAULT (gen_random_uuid()) NOT NULL,
    workspace_id CHAR(32) NOT NULL,
    company_id CHAR(32),
    display_name TEXT NOT NULL,
    email TEXT,
    phone TEXT,
    title TEXT,
    notes TEXT,
    is_deleted BOOLEAN NOT NULL,
    created_at DATETIME DEFAULT CURRENT_TIMESTAMP NOT NULL,
    updated_at DATETIME DEFAULT CURRENT_TIMESTAMP NOT NULL,
    PRIMARY KEY (id),
    FOREIGN KEY(workspace_id) REFERENCES workspace (id) ON DELETE CASCADE,
    FOREIGN KEY(company_id) REFERENCES company (id) ON DELETE SET NULL
);

CREATE TABLE deal (
    id CHAR(32) DEFAULT (gen_random_uuid()) NOT NULL,
    workspace_id CHAR(32) NOT NULL,
    title TEXT NOT NULL,
    company_id CHAR(32),
    contact_id CHAR(32),
    stage VARCHAR(32) NOT NULL,
    value NUMERIC(14, 2),
    currency VARCHAR(8),
    owner_id CHAR(32),
    expected_close DATE,
    notes TEXT,
    board_order INTEGER NOT NULL,
    is_deleted BOOLEAN NOT NULL,
    created_at DATETIME DEFAULT CURRENT_TIMESTAMP NOT NULL,
    updated_at DATETIME DEFAULT CURRENT_TIMESTAMP NOT NULL,
    PRIMARY KEY (id),
    FOREIGN KEY(workspace_id) REFERENCES workspace (id) ON DELETE CASCADE,
    FOREIGN KEY(company_id) REFERENCES company (id) ON DELETE SET NULL,
    FOREIGN KEY(contact_id) REFERENCES contact (id) ON DELETE SET NULL,
    FOREIGN KEY(owner_id) REFERENCES member (id) ON DELETE SET NULL
);

CREATE TABLE managed_agent (
    agent_id CHAR(32) NOT NULL,
    owner_id CHAR(32) NOT NULL,
    instructions TEXT NOT NULL,
    model VARCHAR(120),
    created_at DATETIME DEFAULT CURRENT_TIMESTAMP NOT NULL,
    updated_at DATETIME DEFAULT CURRENT_TIMESTAMP NOT NULL,
    PRIMARY KEY (agent_id),
    FOREIGN KEY(agent_id) REFERENCES member (id) ON DELETE CASCADE,
    FOREIGN KEY(owner_id) REFERENCES member (id) ON DELETE CASCADE
);

CREATE TABLE member (
    id CHAR(32) DEFAULT (gen_random_uuid()) NOT NULL,
    workspace_id CHAR(32) NOT NULL,
    kind VARCHAR(16) NOT NULL,
    display_name TEXT NOT NULL,
    email TEXT,
    password_hash TEXT,
    is_active BOOLEAN NOT NULL,
    created_at DATETIME DEFAULT CURRENT_TIMESTAMP NOT NULL,
    updated_at DATETIME DEFAULT CURRENT_TIMESTAMP NOT NULL,
    PRIMARY KEY (id),
    CONSTRAINT ck_member_kind CHECK (kind in ('human', 'agent')),
    CONSTRAINT uq_member_workspace_email UNIQUE (workspace_id, email),
    FOREIGN KEY(workspace_id) REFERENCES workspace (id) ON DELETE CASCADE
);

CREATE TABLE member_channel (
    id CHAR(32) DEFAULT (gen_random_uuid()) NOT NULL,
    member_id CHAR(32) NOT NULL,
    channel VARCHAR(32) NOT NULL,
    address TEXT NOT NULL,
    prefs JSON NOT NULL,
    created_at DATETIME DEFAULT CURRENT_TIMESTAMP NOT NULL,
    updated_at DATETIME DEFAULT CURRENT_TIMESTAMP NOT NULL,
    PRIMARY KEY (id),
    FOREIGN KEY(member_id) REFERENCES member (id) ON DELETE CASCADE
);

CREATE TABLE model_connection (
    owner_id CHAR(32) NOT NULL,
    encrypted_key TEXT NOT NULL,
    default_model VARCHAR(120) NOT NULL,
    provider VARCHAR(16) NOT NULL,
    created_at DATETIME DEFAULT CURRENT_TIMESTAMP NOT NULL,
    updated_at DATETIME DEFAULT CURRENT_TIMESTAMP NOT NULL,
    PRIMARY KEY (owner_id),
    FOREIGN KEY(owner_id) REFERENCES member (id) ON DELETE CASCADE
);

CREATE TABLE personal_access_token (
    id CHAR(32) DEFAULT (gen_random_uuid()) NOT NULL,
    member_id CHAR(32) NOT NULL,
    token_hash TEXT NOT NULL,
    prefix VARCHAR(16) NOT NULL,
    name VARCHAR(120),
    is_active BOOLEAN NOT NULL,
    last_used_at DATETIME,
    created_at DATETIME DEFAULT CURRENT_TIMESTAMP NOT NULL,
    updated_at DATETIME DEFAULT CURRENT_TIMESTAMP NOT NULL,
    PRIMARY KEY (id),
    FOREIGN KEY(member_id) REFERENCES member (id) ON DELETE CASCADE,
    UNIQUE (token_hash)
);

CREATE TABLE product (
    id CHAR(32) DEFAULT (gen_random_uuid()) NOT NULL,
    workspace_id CHAR(32) NOT NULL,
    name TEXT NOT NULL,
    area_levels JSON NOT NULL,
    created_at DATETIME DEFAULT CURRENT_TIMESTAMP NOT NULL,
    updated_at DATETIME DEFAULT CURRENT_TIMESTAMP NOT NULL,
    PRIMARY KEY (id),
    FOREIGN KEY(workspace_id) REFERENCES workspace (id) ON DELETE CASCADE
);

CREATE TABLE product_area (
    id CHAR(32) DEFAULT (gen_random_uuid()) NOT NULL,
    product_id CHAR(32) NOT NULL,
    parent_id CHAR(32),
    level_name TEXT,
    name TEXT NOT NULL,
    path TEXT,
    created_at DATETIME DEFAULT CURRENT_TIMESTAMP NOT NULL,
    updated_at DATETIME DEFAULT CURRENT_TIMESTAMP NOT NULL,
    PRIMARY KEY (id),
    FOREIGN KEY(product_id) REFERENCES product (id) ON DELETE CASCADE,
    FOREIGN KEY(parent_id) REFERENCES product_area (id) ON DELETE CASCADE
);

CREATE TABLE sprint (
    id CHAR(32) DEFAULT (gen_random_uuid()) NOT NULL,
    workspace_id CHAR(32) NOT NULL,
    product_id CHAR(32) NOT NULL,
    name TEXT NOT NULL,
    company_id CHAR(32),
    goal TEXT,
    starts_on DATE NOT NULL,
    ends_on DATE NOT NULL,
    state VARCHAR(16) NOT NULL,
    capacity_hours NUMERIC(7, 2),
    closed_at DATETIME,
    created_at DATETIME DEFAULT CURRENT_TIMESTAMP NOT NULL,
    updated_at DATETIME DEFAULT CURRENT_TIMESTAMP NOT NULL,
    PRIMARY KEY (id),
    CONSTRAINT ck_sprint_state CHECK (state in ('planned', 'active', 'closed')),
    CONSTRAINT ck_sprint_dates CHECK (ends_on >= starts_on),
    FOREIGN KEY(workspace_id) REFERENCES workspace (id) ON DELETE CASCADE,
    FOREIGN KEY(product_id) REFERENCES product (id) ON DELETE CASCADE,
    FOREIGN KEY(company_id) REFERENCES company (id) ON DELETE SET NULL
);

CREATE TABLE task (
    id CHAR(32) DEFAULT (gen_random_uuid()) NOT NULL,
    workspace_id CHAR(32) NOT NULL,
    product_id CHAR(32) NOT NULL,
    type_key VARCHAR(64) NOT NULL,
    title TEXT NOT NULL,
    description TEXT,
    status VARCHAR(32) NOT NULL,
    priority VARCHAR(16) NOT NULL,
    area_id CHAR(32),
    assignee_id CHAR(32),
    reporter_id CHAR(32),
    deal_id CHAR(32),
    company_id CHAR(32),
    parent_id CHAR(32),
    sprint_id CHAR(32),
    start_date DATE,
    due_date DATE,
    estimate_hours NUMERIC(6, 2),
    board_order INTEGER NOT NULL,
    custom_fields JSON NOT NULL,
    is_deleted BOOLEAN NOT NULL,
    created_at DATETIME DEFAULT CURRENT_TIMESTAMP NOT NULL,
    updated_at DATETIME DEFAULT CURRENT_TIMESTAMP NOT NULL,
    PRIMARY KEY (id),
    CONSTRAINT ck_task_priority CHECK (priority in ('low', 'medium', 'high')),
    FOREIGN KEY(workspace_id) REFERENCES workspace (id) ON DELETE CASCADE,
    FOREIGN KEY(product_id) REFERENCES product (id) ON DELETE CASCADE,
    FOREIGN KEY(area_id) REFERENCES product_area (id) ON DELETE SET NULL,
    FOREIGN KEY(assignee_id) REFERENCES member (id) ON DELETE SET NULL,
    FOREIGN KEY(reporter_id) REFERENCES member (id) ON DELETE SET NULL,
    FOREIGN KEY(deal_id) REFERENCES deal (id) ON DELETE SET NULL,
    FOREIGN KEY(company_id) REFERENCES company (id) ON DELETE SET NULL,
    FOREIGN KEY(parent_id) REFERENCES task (id) ON DELETE SET NULL,
    FOREIGN KEY(sprint_id) REFERENCES sprint (id) ON DELETE SET NULL
);

CREATE TABLE task_event (
    id CHAR(32) DEFAULT (gen_random_uuid()) NOT NULL,
    workspace_id CHAR(32) NOT NULL,
    task_id CHAR(32) NOT NULL,
    actor_id CHAR(32),
    kind VARCHAR(32) NOT NULL,
    field VARCHAR(64),
    old_value TEXT,
    new_value TEXT,
    created_at DATETIME DEFAULT CURRENT_TIMESTAMP NOT NULL,
    PRIMARY KEY (id),
    FOREIGN KEY(workspace_id) REFERENCES workspace (id) ON DELETE CASCADE,
    FOREIGN KEY(task_id) REFERENCES task (id) ON DELETE CASCADE,
    FOREIGN KEY(actor_id) REFERENCES member (id) ON DELETE SET NULL
);

CREATE TABLE task_type (
    id CHAR(32) DEFAULT (gen_random_uuid()) NOT NULL,
    product_id CHAR(32) NOT NULL,
    "key" VARCHAR(64) NOT NULL,
    name TEXT NOT NULL,
    description TEXT,
    default_assignee_kind VARCHAR(16) NOT NULL,
    create_fields JSON NOT NULL,
    detail_fields JSON NOT NULL,
    created_at DATETIME DEFAULT CURRENT_TIMESTAMP NOT NULL,
    updated_at DATETIME DEFAULT CURRENT_TIMESTAMP NOT NULL,
    PRIMARY KEY (id),
    CONSTRAINT ck_task_type_assignee_kind CHECK (default_assignee_kind in ('human', 'agent', 'any')),
    CONSTRAINT uq_task_type_product_key UNIQUE (product_id, "key"),
    FOREIGN KEY(product_id) REFERENCES product (id) ON DELETE CASCADE
);

CREATE TABLE webhook (
    id CHAR(32) DEFAULT (gen_random_uuid()) NOT NULL,
    workspace_id CHAR(32) NOT NULL,
    url TEXT NOT NULL,
    secret TEXT NOT NULL,
    events JSON NOT NULL,
    is_active BOOLEAN NOT NULL,
    created_at DATETIME DEFAULT CURRENT_TIMESTAMP NOT NULL,
    updated_at DATETIME DEFAULT CURRENT_TIMESTAMP NOT NULL,
    PRIMARY KEY (id),
    FOREIGN KEY(workspace_id) REFERENCES workspace (id) ON DELETE CASCADE
);

CREATE TABLE workspace (
    id CHAR(32) DEFAULT (gen_random_uuid()) NOT NULL,
    name TEXT NOT NULL,
    slug VARCHAR(64) NOT NULL,
    crm_stages JSON,
    created_at DATETIME DEFAULT CURRENT_TIMESTAMP NOT NULL,
    updated_at DATETIME DEFAULT CURRENT_TIMESTAMP NOT NULL,
    PRIMARY KEY (id),
    UNIQUE (slug)
);

CREATE INDEX ix_agent_activity_session_id ON agent_activity (session_id);

CREATE INDEX ix_agent_session_agent_id ON agent_session (agent_id);

CREATE INDEX ix_agent_session_task_id ON agent_session (task_id);

CREATE INDEX ix_ai_attempt_state ON ai_attempt (state);

CREATE INDEX ix_ai_launch_template_owner_id ON ai_launch_template (owner_id);

CREATE INDEX ix_api_key_agent_id ON api_key (agent_id);

CREATE INDEX ix_attachment_comment_id ON attachment (comment_id);

CREATE INDEX ix_attachment_task_id ON attachment (task_id);

CREATE INDEX ix_comment_task_id ON comment (task_id);

CREATE INDEX ix_company_is_deleted ON company (is_deleted);

CREATE INDEX ix_company_workspace_id ON company (workspace_id);

CREATE INDEX ix_contact_company_id ON contact (company_id);

CREATE INDEX ix_contact_is_deleted ON contact (is_deleted);

CREATE INDEX ix_contact_workspace_id ON contact (workspace_id);

CREATE INDEX ix_deal_company_id ON deal (company_id);

CREATE INDEX ix_deal_is_deleted ON deal (is_deleted);

CREATE INDEX ix_deal_stage ON deal (stage);

CREATE INDEX ix_deal_workspace_id ON deal (workspace_id);

CREATE INDEX ix_managed_agent_owner_id ON managed_agent (owner_id);

CREATE INDEX ix_member_channel_member_id ON member_channel (member_id);

CREATE INDEX ix_member_workspace_id ON member (workspace_id);

CREATE INDEX ix_personal_access_token_member_id ON personal_access_token (member_id);

CREATE INDEX ix_personal_access_token_prefix ON personal_access_token (prefix);

CREATE INDEX ix_product_area_parent_id ON product_area (parent_id);

CREATE INDEX ix_product_area_product_id ON product_area (product_id);

CREATE INDEX ix_product_workspace_id ON product (workspace_id);

CREATE INDEX ix_sprint_company_id ON sprint (company_id);

CREATE INDEX ix_sprint_product_id ON sprint (product_id);

CREATE INDEX ix_sprint_state ON sprint (state);

CREATE INDEX ix_sprint_workspace_id ON sprint (workspace_id);

CREATE INDEX ix_task_area_id ON task (area_id);

CREATE INDEX ix_task_assignee_id ON task (assignee_id);

CREATE INDEX ix_task_company_id ON task (company_id);

CREATE INDEX ix_task_deal_id ON task (deal_id);

CREATE INDEX ix_task_event_created_at ON task_event (created_at);

CREATE INDEX ix_task_event_task_id ON task_event (task_id);

CREATE INDEX ix_task_event_workspace_id ON task_event (workspace_id);

CREATE INDEX ix_task_is_deleted ON task (is_deleted);

CREATE INDEX ix_task_parent_id ON task (parent_id);

CREATE INDEX ix_task_product_id ON task (product_id);

CREATE INDEX ix_task_sprint_id ON task (sprint_id);

CREATE INDEX ix_task_status ON task (status);

CREATE INDEX ix_task_type_product_id ON task_type (product_id);

CREATE INDEX ix_task_workspace_id ON task (workspace_id);

CREATE INDEX ix_webhook_workspace_id ON webhook (workspace_id);
