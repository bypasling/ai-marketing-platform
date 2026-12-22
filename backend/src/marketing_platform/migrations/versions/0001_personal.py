"""Personal accounts, workspace boundaries, immutable change history."""

from alembic import op

revision = "0001_personal"
down_revision = None

TABLES = (
    """CREATE TABLE accounts (
        id uuid PRIMARY KEY,
        username varchar(96) NOT NULL UNIQUE CHECK (username = lower(username)),
        password_hash text NOT NULL,
        is_primary boolean NOT NULL DEFAULT false,
        enabled boolean NOT NULL DEFAULT true,
        created_at timestamptz NOT NULL DEFAULT now()
    )""",
    "CREATE UNIQUE INDEX one_primary ON accounts (is_primary) WHERE is_primary",
    """CREATE TABLE sessions (
        digest varchar(64) PRIMARY KEY,
        account_id uuid NOT NULL REFERENCES accounts(id),
        created_at timestamptz NOT NULL DEFAULT now(),
        expires_at timestamptz NOT NULL,
        revoked_at timestamptz
    )""",
    "CREATE INDEX sessions_by_user ON sessions (account_id, expires_at)",
    "CREATE INDEX session_expiry ON sessions (expires_at)",
    """CREATE TABLE login_limits (
        bucket varchar(64) PRIMARY KEY, failures integer NOT NULL,
        expires_at timestamptz NOT NULL
    )""",
    "CREATE INDEX limits_expiry ON login_limits (expires_at)",
    """CREATE TABLE workspaces (
        id uuid PRIMARY KEY,
        name varchar(80) NOT NULL CHECK(length(btrim(name))>0),
        created_by uuid NOT NULL REFERENCES accounts(id),
        create_key varchar(128) NOT NULL,
        original_name varchar(80) NOT NULL,
        created_at timestamptz NOT NULL DEFAULT now(),
        feature_version bigint NOT NULL DEFAULT 0 CHECK (feature_version>=0),
        overrides jsonb NOT NULL DEFAULT '{}',
        pauses jsonb NOT NULL DEFAULT '{}',
        UNIQUE (created_by, create_key)
    )""",
    """CREATE TABLE memberships (
        workspace_id uuid NOT NULL REFERENCES workspaces(id),
        account_id uuid NOT NULL REFERENCES accounts(id),
        role varchar(16) NOT NULL CHECK (role IN ('owner','admin','operator','viewer')),
        created_at timestamptz NOT NULL DEFAULT now(),
        PRIMARY KEY (workspace_id, account_id)
    )""",
    "CREATE INDEX workspace_for_member ON memberships (account_id,workspace_id)",
    """CREATE TABLE feature_versions (
        workspace_id uuid NOT NULL REFERENCES workspaces(id),
        version bigint NOT NULL,
        actor_id uuid NOT NULL REFERENCES accounts(id),
        action varchar(64) NOT NULL,
        reason varchar(300) NOT NULL,
        changes jsonb NOT NULL,
        snapshot jsonb NOT NULL,
        created_at timestamptz NOT NULL DEFAULT now(),
        PRIMARY KEY (workspace_id, version)
    )""",
    """CREATE TABLE audit_events (
        id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
        workspace_id uuid NOT NULL REFERENCES workspaces(id),
        actor_id uuid NOT NULL REFERENCES accounts(id),
        action varchar(64) NOT NULL,
        detail jsonb NOT NULL,
        created_at timestamptz NOT NULL DEFAULT now()
    )""",
    "CREATE INDEX audit_by_workspace ON audit_events (workspace_id, id DESC)",
)


def upgrade() -> None:
    for statement in TABLES:
        op.execute(statement)
    current_ws = "NULLIF(current_setting('amp.workspace_id',true),'')::uuid"
    actor = "NULLIF(current_setting('amp.account_id',true),'')::uuid"
    for table in ("workspaces", "memberships", "feature_versions", "audit_events"):
        op.execute(f"ALTER TABLE {table} ENABLE ROW LEVEL SECURITY")
        op.execute(f"ALTER TABLE {table} FORCE ROW LEVEL SECURITY")
        col = "id" if table == "workspaces" else "workspace_id"
        matches = f"{col} = {current_ws}"
        if table in ("feature_versions", "audit_events"):
            # The runtime has no policy allowing UPDATE or DELETE of journal rows.
            op.execute(f"CREATE POLICY view_scope ON {table} FOR SELECT USING ({matches})")
            op.execute(f"CREATE POLICY append_scope ON {table} FOR INSERT WITH CHECK ({matches})")
        else:
            op.execute(
                f"CREATE POLICY active_scope ON {table} FOR ALL "
                f"USING ({matches}) WITH CHECK ({matches})"
            )
    # Account context is set from the session before a workspace can be selected.
    op.execute(
        "CREATE POLICY own_membership ON memberships FOR SELECT "
        f"USING ({current_ws} IS NULL AND account_id = {actor})"
    )
    op.execute(
        "CREATE POLICY list_mine ON workspaces FOR SELECT "
        f"USING ({current_ws} IS NULL AND id IN "
        f"(SELECT workspace_id FROM memberships WHERE account_id = {actor}))"
    )


def downgrade() -> None:
    raise RuntimeError("No automatic drop of user data. Restore a verified backup.")
