"""Product evidence, source revisions, leads and sales. Preserve the personal schema."""

from alembic import op

revision = "0002_acquisition"
down_revision = "0001_personal"


def table(name: str, columns: str, *, mutable: bool = False) -> None:
    op.execute(f"""CREATE TABLE {name} (
        workspace_id uuid NOT NULL REFERENCES workspaces(id),
        created_at timestamptz NOT NULL DEFAULT now(),
        {columns}
    )""")
    scope = "workspace_id = NULLIF(current_setting('amp.workspace_id',true),'')::uuid"
    op.execute(f"ALTER TABLE {name} ENABLE ROW LEVEL SECURITY")
    op.execute(f"ALTER TABLE {name} FORCE ROW LEVEL SECURITY")
    op.execute(f"CREATE POLICY read_local ON {name} FOR SELECT USING ({scope})")
    op.execute(f"CREATE POLICY add_local ON {name} FOR INSERT WITH CHECK ({scope})")
    if mutable:
        op.execute(
            f"CREATE POLICY edit_local ON {name} FOR UPDATE USING ({scope}) WITH CHECK ({scope})"
        )


def upgrade() -> None:
    table(
        "products",
        """
        id uuid NOT NULL,
        version integer NOT NULL CHECK(version>0),
        PRIMARY KEY(workspace_id,id)
    """,
        mutable=True,
    )
    table(
        "product_versions",
        """
        product_id uuid NOT NULL,
        version integer NOT NULL CHECK(version>0),
        actor_id uuid NOT NULL REFERENCES accounts(id),
        profile jsonb NOT NULL,
        PRIMARY KEY(workspace_id,product_id,version),
        FOREIGN KEY(workspace_id,product_id) REFERENCES products(workspace_id,id)
    """,
    )
    table(
        "business_requests",
        """
        actor_id uuid NOT NULL REFERENCES accounts(id),
        route text NOT NULL,
        request_key varchar(160) NOT NULL,
        fingerprint text NOT NULL,
        receipt jsonb NOT NULL,
        PRIMARY KEY(workspace_id,actor_id,route,request_key)
    """,
    )
    table(
        "import_batches",
        """
        id uuid NOT NULL,actor_id uuid NOT NULL REFERENCES accounts(id),
        kind text NOT NULL CHECK(kind IN ('form','file','hook')),
        product_id uuid NOT NULL,product_version integer NOT NULL,
        report jsonb NOT NULL,
        PRIMARY KEY(workspace_id,id),
        FOREIGN KEY(workspace_id,product_id,product_version)
         REFERENCES product_versions(workspace_id,product_id,version)
    """,
    )
    table(
        "signals",
        """
        id uuid NOT NULL,channel varchar(60) NOT NULL,
        account varchar(96) NOT NULL,external_id varchar(160) NOT NULL,
        revision integer NOT NULL CHECK(revision>0),
        PRIMARY KEY(workspace_id,id),
        UNIQUE(workspace_id,channel,account,external_id)
    """,
        mutable=True,
    )
    table(
        "signal_revisions",
        """
        signal_id uuid NOT NULL,revision integer NOT NULL CHECK(revision>0),
        batch_id uuid NOT NULL,fingerprint text NOT NULL,body jsonb NOT NULL,
        expires_at timestamptz,withdrawn boolean NOT NULL,
        PRIMARY KEY(workspace_id,signal_id,revision),
        FOREIGN KEY(workspace_id,signal_id) REFERENCES signals(workspace_id,id),
        FOREIGN KEY(workspace_id,batch_id) REFERENCES import_batches(workspace_id,id)
         DEFERRABLE INITIALLY DEFERRED
    """,
    )
    table(
        "leads",
        """
        id uuid NOT NULL,product_id uuid NOT NULL,product_version integer NOT NULL,
        signal_id uuid NOT NULL,revision integer NOT NULL,
        version integer NOT NULL CHECK(version>0),
        status text NOT NULL CHECK(status IN ('pending','valid','missing','excluded','expired')),
        reviewed boolean NOT NULL DEFAULT false,
        grade varchar(1),score smallint CHECK(score BETWEEN 0 AND 100),
        result jsonb NOT NULL,updated_at timestamptz NOT NULL DEFAULT now(),
        PRIMARY KEY(workspace_id,id),UNIQUE(workspace_id,product_id,signal_id),
        FOREIGN KEY(workspace_id,product_id,product_version)
         REFERENCES product_versions(workspace_id,product_id,version),
        FOREIGN KEY(workspace_id,signal_id,revision)
         REFERENCES signal_revisions(workspace_id,signal_id,revision)
    """,
        mutable=True,
    )
    op.execute(
        "CREATE INDEX leads_inbox ON leads(workspace_id,score DESC NULLS LAST,updated_at DESC,id DESC)"
    )
    op.execute("CREATE INDEX leads_source ON leads(workspace_id,signal_id)")
    op.execute("CREATE INDEX leads_filters ON leads(workspace_id,product_id,status,grade)")
    table(
        "lead_assessments",
        """
        lead_id uuid NOT NULL,version integer NOT NULL,
        actor_id uuid NOT NULL REFERENCES accounts(id),
        product_id uuid NOT NULL,product_version integer NOT NULL,
        signal_id uuid NOT NULL,revision integer NOT NULL,
        feature_version bigint NOT NULL, result jsonb NOT NULL,
        PRIMARY KEY(workspace_id,lead_id,version),
        FOREIGN KEY(workspace_id,lead_id) REFERENCES leads(workspace_id,id),
        FOREIGN KEY(workspace_id,product_id,product_version)
         REFERENCES product_versions(workspace_id,product_id,version),
        FOREIGN KEY(workspace_id,signal_id,revision)
         REFERENCES signal_revisions(workspace_id,signal_id,revision)
    """,
    )
    table(
        "sales_customers",
        """
        id uuid NOT NULL,name varchar(160) NOT NULL,profile text NOT NULL,
        PRIMARY KEY(workspace_id,id)
    """,
    )
    table(
        "deals",
        """
        id uuid NOT NULL,customer_id uuid NOT NULL,lead_id uuid NOT NULL,
        stage text NOT NULL CHECK(stage IN ('initial','demo','quoted','negotiation','won','lost')),
        owner_id uuid NOT NULL REFERENCES accounts(id),
        amount numeric(15,2) CHECK(amount>=0),
        next_at timestamptz,version integer NOT NULL CHECK(version>0),
        updated_at timestamptz NOT NULL DEFAULT now(),
        PRIMARY KEY(workspace_id,id),UNIQUE(workspace_id,lead_id),
        FOREIGN KEY(workspace_id,customer_id) REFERENCES sales_customers(workspace_id,id),
        FOREIGN KEY(workspace_id,lead_id) REFERENCES leads(workspace_id,id)
    """,
        mutable=True,
    )
    op.execute("CREATE INDEX sales_due ON deals(workspace_id,next_at,id)")
    table(
        "lead_events",
        """
        id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
        lead_id uuid NOT NULL,actor_id uuid NOT NULL REFERENCES accounts(id),
        kind text NOT NULL,details jsonb NOT NULL,
        FOREIGN KEY(workspace_id,lead_id) REFERENCES leads(workspace_id,id)
    """,
    )
    op.execute("CREATE INDEX event_timeline ON lead_events(workspace_id,lead_id,id DESC)")
    table(
        "outbox",
        """
        id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
        event_type text NOT NULL,aggregate_id uuid NOT NULL,version integer NOT NULL,
        payload jsonb NOT NULL,delivered_at timestamptz,
        UNIQUE(workspace_id,event_type,aggregate_id,version)
    """,
        mutable=True,
    )
    op.execute("CREATE INDEX outbox_pending ON outbox(workspace_id,id) WHERE delivered_at IS NULL")
    table(
        "model_jobs",
        """
        id uuid NOT NULL,lead_id uuid NOT NULL,lead_version integer NOT NULL,
        actor_id uuid NOT NULL REFERENCES accounts(id),
        endpoint text NOT NULL,model text NOT NULL,
        state text NOT NULL CHECK(state IN ('queued','running','done','failed','stale')),
        claim_id uuid,lease_until timestamptz,feature_version bigint NOT NULL,
        output jsonb,reason text,updated_at timestamptz NOT NULL DEFAULT now(),
        PRIMARY KEY(workspace_id,id),
        FOREIGN KEY(workspace_id,lead_id) REFERENCES leads(workspace_id,id)
    """,
        mutable=True,
    )
    op.execute("CREATE INDEX model_history ON model_jobs(workspace_id,lead_id,created_at DESC)")


def downgrade() -> None:
    raise RuntimeError("No automatic drop of personal data. Restore a verified backup.")
