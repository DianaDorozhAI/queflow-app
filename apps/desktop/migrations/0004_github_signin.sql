CREATE TABLE github_identity (
    member_id CHAR(32) NOT NULL PRIMARY KEY REFERENCES member (id) ON DELETE CASCADE,
    github_id BIGINT NOT NULL
);
CREATE INDEX ix_github_identity_github_id ON github_identity (github_id);
INSERT INTO github_identity (member_id, github_id)
SELECT member_id, github_id FROM github_connection;
