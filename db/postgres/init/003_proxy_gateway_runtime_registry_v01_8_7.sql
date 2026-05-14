begin;

alter table proxy_gateway.clients
    add column if not exists online boolean not null default false,
    add column if not exists active_session_id text,
    add column if not exists last_seen_at timestamptz,
    add column if not exists last_connected_at timestamptz,
    add column if not exists last_disconnected_at timestamptz;

create table if not exists proxy_gateway.client_connections (
    session_id text primary key,
    client_id text not null,
    proxy_id text not null,
    subject_json jsonb not null default '{}'::jsonb,
    metadata_json jsonb not null default '{}'::jsonb,
    connected boolean not null default true,
    connected_at timestamptz not null default now(),
    disconnected_at timestamptz,
    last_seen_at timestamptz not null default now(),
    created_at timestamptz not null default now(),
    updated_at timestamptz not null default now()
);

create index if not exists idx_client_connections_client_id
    on proxy_gateway.client_connections(client_id);

create index if not exists idx_client_connections_proxy_id
    on proxy_gateway.client_connections(proxy_id);

create index if not exists idx_client_connections_connected_last_seen
    on proxy_gateway.client_connections(connected, last_seen_at desc);

create index if not exists idx_clients_online_last_seen
    on proxy_gateway.clients(online, last_seen_at desc);

alter table proxy_gateway.workers
    add column if not exists status text not null default 'unknown',
    add column if not exists last_presence_json jsonb not null default '{}'::jsonb;

create index if not exists idx_workers_status_last_seen
    on proxy_gateway.workers(status, last_seen_at desc);

alter table proxy_gateway.proxies
    add column if not exists status text not null default 'online';

create index if not exists idx_proxies_status_last_seen
    on proxy_gateway.proxies(status, last_seen_at desc);

commit;
