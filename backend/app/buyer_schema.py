"""PostgreSQL tables for private requests and opt-in storefront records."""
SCOPED = ("buyer_links", "buyer_cases", "buyer_profiles")
SCHEMA = (
    """CREATE TABLE buyer_links (
        tenant_id TEXT NOT NULL, order_id TEXT NOT NULL, digest BYTEA NOT NULL,
        expires TIMESTAMPTZ NOT NULL, recipient BYTEA NOT NULL,
        PRIMARY KEY(tenant_id,order_id), UNIQUE(tenant_id,digest),
        FOREIGN KEY(tenant_id,order_id) REFERENCES orders(tenant_id,order_id) ON DELETE CASCADE)""",
    """CREATE TABLE buyer_cases (
        tenant_id TEXT NOT NULL, order_id TEXT NOT NULL, id TEXT NOT NULL, kind TEXT NOT NULL,
        note TEXT, status TEXT NOT NULL DEFAULT 'pending',
        created_at TIMESTAMPTZ NOT NULL DEFAULT now(), updated_at TIMESTAMPTZ NOT NULL DEFAULT now(),
        PRIMARY KEY(tenant_id,id), FOREIGN KEY(tenant_id,order_id)
        REFERENCES orders(tenant_id,order_id) ON DELETE CASCADE)""",
    """CREATE INDEX buyer_order_cases ON buyer_cases (tenant_id,order_id)""",
    """CREATE INDEX buyer_case_queue ON buyer_cases (tenant_id,status,updated_at)""",
    """CREATE TABLE buyer_profiles (
        tenant_id TEXT NOT NULL, shop TEXT NOT NULL, published_at TIMESTAMPTZ NOT NULL DEFAULT now(),
        PRIMARY KEY(tenant_id,shop), FOREIGN KEY(tenant_id,shop)
        REFERENCES merchant_connectors(tenant_id,id) ON DELETE CASCADE)""",
)

V5_SCHEMA = (
    "ALTER TABLE buyer_cases ADD COLUMN category TEXT NOT NULL DEFAULT 'other'",
    "ALTER TABLE buyer_cases ADD COLUMN seller_response TEXT",
    "ALTER TABLE buyer_cases ADD COLUMN responded_at TIMESTAMPTZ",
    "ALTER TABLE buyer_profiles ADD COLUMN display_name TEXT NOT NULL DEFAULT ''",
    "ALTER TABLE buyer_profiles ADD COLUMN website_url TEXT NOT NULL DEFAULT ''",
    "ALTER TABLE buyer_profiles ADD COLUMN return_policy_url TEXT NOT NULL DEFAULT ''",
    "ALTER TABLE buyer_profiles ADD COLUMN support_contact TEXT NOT NULL DEFAULT ''",
    """ALTER TABLE buyer_profiles ADD COLUMN verification_level TEXT NOT NULL DEFAULT 'store_verified'
        CHECK (verification_level IN ('unverified','store_verified','business_reviewed'))""",
    "ALTER TABLE buyer_profiles ADD COLUMN badge_enabled BOOLEAN NOT NULL DEFAULT FALSE",
    "CREATE INDEX buyer_profiles_website ON buyer_profiles (website_url) WHERE website_url <> ''",
)
