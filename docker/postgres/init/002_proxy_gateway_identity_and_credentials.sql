begin;

create extension if not exists pgcrypto;

alter table proxy_gateway.users
    add column if not exists username text,
    add column if not exists email text,
    add column if not exists auth_provider text not null default 'postgres_local',
    add column if not exists password_hash text,
    add column if not exists metadata_json jsonb not null default '{}'::jsonb;

create unique index if not exists idx_users_username_unique
    on proxy_gateway.users(lower(username))
    where username is not null;

create unique index if not exists idx_users_email_unique
    on proxy_gateway.users(lower(email))
    where email is not null;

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

alter table proxy_gateway.user_roles
    add column if not exists source_provider_id text;

alter table proxy_gateway.sessions
    alter column session_id set default gen_random_uuid()::text;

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

update proxy_gateway.users
set username = user_id
where username is null;

update proxy_gateway.users
set auth_provider = 'postgres_local'
where auth_provider is null or auth_provider = '';

commit;
