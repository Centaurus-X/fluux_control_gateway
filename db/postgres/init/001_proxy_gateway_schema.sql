begin;

create extension if not exists pgcrypto;

create schema if not exists proxy_gateway;

create table if not exists proxy_gateway.identity_providers (
    provider_id text primary key,
    provider_kind text not null check (provider_kind in ('local_dev', 'postgres', 'ldap', 'oidc', 'mtls')),
    display_name text not null default '',
    enabled boolean not null default false,
    primary_provider boolean not null default false,
    config_ref text not null default '',
    metadata_json jsonb not null default '{}'::jsonb,
    created_at timestamptz not null default now(),
    updated_at timestamptz not null default now()
);

create table if not exists proxy_gateway.users (
    user_id text primary key,
    external_subject text,
    username text,
    email text,
    display_name text not null,
    enabled boolean not null default true,
    auth_provider text not null default 'postgres_local',
    password_hash text,
    session_version integer not null default 1,
    metadata_json jsonb not null default '{}'::jsonb,
    created_at timestamptz not null default now(),
    updated_at timestamptz not null default now()
);

create unique index if not exists idx_users_username_unique
    on proxy_gateway.users(lower(username))
    where username is not null;

create unique index if not exists idx_users_email_unique
    on proxy_gateway.users(lower(email))
    where email is not null;

create table if not exists proxy_gateway.external_identities (
    provider_id text not null references proxy_gateway.identity_providers(provider_id) on delete restrict,
    external_subject text not null,
    user_id text not null references proxy_gateway.users(user_id) on delete cascade,
    username text,
    email text,
    display_name text not null default '',
    last_login_at timestamptz,
    raw_profile_json jsonb not null default '{}'::jsonb,
    created_at timestamptz not null default now(),
    updated_at timestamptz not null default now(),
    primary key (provider_id, external_subject)
);

create index if not exists idx_external_identities_user_id
    on proxy_gateway.external_identities(user_id);

create table if not exists proxy_gateway.roles (
    role_id text primary key,
    description text not null default '',
    created_at timestamptz not null default now()
);

create table if not exists proxy_gateway.user_roles (
    user_id text not null references proxy_gateway.users(user_id) on delete cascade,
    role_id text not null references proxy_gateway.roles(role_id) on delete cascade,
    source_provider_id text,
    primary key (user_id, role_id)
);

create table if not exists proxy_gateway.service_accounts (
    service_account_id text primary key,
    display_name text not null,
    enabled boolean not null default true,
    secret_hash text,
    created_at timestamptz not null default now(),
    updated_at timestamptz not null default now()
);

create table if not exists proxy_gateway.sessions (
    session_id text primary key default gen_random_uuid()::text,
    token_hash text not null unique,
    subject_kind text not null,
    subject_ref text not null,
    tenant_ref text,
    roles_json jsonb not null default '[]'::jsonb,
    session_version integer not null default 1,
    created_at timestamptz not null default now(),
    expires_at timestamptz not null,
    revoked_at timestamptz
);

create index if not exists idx_sessions_subject on proxy_gateway.sessions(subject_kind, subject_ref);
create index if not exists idx_sessions_token_hash on proxy_gateway.sessions(token_hash);

create table if not exists proxy_gateway.clients (
    client_id text primary key,
    subject_kind text not null,
    subject_ref text not null,
    display_name text not null default '',
    enabled boolean not null default true,
    metadata_json jsonb not null default '{}'::jsonb,
    created_at timestamptz not null default now(),
    updated_at timestamptz not null default now()
);

create table if not exists proxy_gateway.workers (
    worker_id text primary key,
    display_name text not null default '',
    enabled boolean not null default true,
    capabilities_json jsonb not null default '[]'::jsonb,
    metadata_json jsonb not null default '{}'::jsonb,
    last_seen_at timestamptz,
    created_at timestamptz not null default now(),
    updated_at timestamptz not null default now()
);

create table if not exists proxy_gateway.proxies (
    proxy_id text primary key,
    display_name text not null default '',
    enabled boolean not null default true,
    metadata_json jsonb not null default '{}'::jsonb,
    last_seen_at timestamptz,
    created_at timestamptz not null default now(),
    updated_at timestamptz not null default now()
);

create table if not exists proxy_gateway.masters (
    master_id text primary key,
    display_name text not null default '',
    enabled boolean not null default true,
    metadata_json jsonb not null default '{}'::jsonb,
    last_seen_at timestamptz,
    created_at timestamptz not null default now(),
    updated_at timestamptz not null default now()
);

create table if not exists proxy_gateway.acl_rules (
    rule_id text primary key,
    priority integer not null default 100,
    enabled boolean not null default true,
    effect text not null check (effect in ('allow', 'deny')),
    subject_kind text not null default '*',
    subject_ref text not null default '*',
    roles_json jsonb not null default '[]'::jsonb,
    actions_json jsonb not null default '["*"]'::jsonb,
    topic_filters_json jsonb not null default '["#"]'::jsonb,
    resource_json jsonb not null default '{}'::jsonb,
    description text not null default '',
    created_at timestamptz not null default now(),
    updated_at timestamptz not null default now()
);

create index if not exists idx_acl_rules_priority on proxy_gateway.acl_rules(priority, rule_id);

create table if not exists proxy_gateway.audit_log (
    audit_id bigint generated always as identity primary key,
    event_type text not null,
    subject_json jsonb not null default '{}'::jsonb,
    resource_json jsonb not null default '{}'::jsonb,
    outcome text not null default 'info',
    details_json jsonb not null default '{}'::jsonb,
    created_at timestamptz not null default now()
);

create index if not exists idx_audit_log_created_at on proxy_gateway.audit_log(created_at desc);
create index if not exists idx_audit_log_event_type on proxy_gateway.audit_log(event_type);

insert into proxy_gateway.identity_providers(provider_id, provider_kind, display_name, enabled, primary_provider, config_ref)
values
    ('local_dev', 'local_dev', 'Local development provider', true, false, 'identity.local_dev'),
    ('postgres_local', 'postgres', 'PostgreSQL local credential provider', true, true, 'identity.providers.postgres'),
    ('openldap_default', 'ldap', 'OpenLDAP optional provider', false, false, 'identity.providers.ldap')
on conflict (provider_id) do update set
    provider_kind = excluded.provider_kind,
    display_name = excluded.display_name,
    config_ref = excluded.config_ref,
    updated_at = now();

insert into proxy_gateway.roles(role_id, description)
values
    ('admin', 'Full proxy administration role'),
    ('engineer', 'Engineering user allowed to read and publish worker commands'),
    ('operator', 'Operator user allowed to read worker state and events'),
    ('service', 'Service integration role')
on conflict (role_id) do nothing;

insert into proxy_gateway.users(user_id, username, email, display_name, enabled, auth_provider, password_hash)
values
    ('user_admin', 'admin', null, 'Development Admin', true, 'postgres_local', null),
    ('user_engineering', 'engineer', null, 'Development Engineering User', true, 'postgres_local', null)
on conflict (user_id) do nothing;

insert into proxy_gateway.user_roles(user_id, role_id, source_provider_id)
values
    ('user_admin', 'admin', 'postgres_local'),
    ('user_admin', 'service', 'postgres_local'),
    ('user_engineering', 'engineer', 'postgres_local'),
    ('user_engineering', 'operator', 'postgres_local')
on conflict do nothing;

insert into proxy_gateway.workers(worker_id, display_name, enabled, capabilities_json)
values
    ('worker_fn_01', 'Development Worker FN 01', true, '["runtime", "mqtt_gateway"]'::jsonb)
on conflict (worker_id) do nothing;

insert into proxy_gateway.acl_rules(
    rule_id, priority, enabled, effect, subject_kind, subject_ref,
    roles_json, actions_json, topic_filters_json, description
)
values
    (
        'allow_admin_all', 900, true, 'allow', 'user', '*',
        '["admin"]'::jsonb, '["*"]'::jsonb, '["#"]'::jsonb,
        'Admin can access all topics and actions.'
    ),
    (
        'allow_engineer_worker_read', 100, true, 'allow', 'user', '*',
        '["engineer", "operator"]'::jsonb,
        '["subscribe"]'::jsonb,
        '["worker/+/event/+", "worker/+/reply/+", "worker/+/presence", "worker/+/snapshot/+"]'::jsonb,
        'Engineering and operator users can read worker events, replies, presence, and snapshots.'
    ),
    (
        'allow_engineer_worker_commands', 110, true, 'allow', 'user', '*',
        '["engineer"]'::jsonb,
        '["publish"]'::jsonb,
        '["worker/+/command/+"]'::jsonb,
        'Engineering users can publish worker commands.'
    )
on conflict (rule_id) do nothing;

commit;
