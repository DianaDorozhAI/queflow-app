ALTER TABLE project_rule ADD COLUMN check_config JSON;
ALTER TABLE task_github_branch ADD COLUMN rule_review JSON;
