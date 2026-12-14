-- À exécuter une fois dans Supabase > SQL Editor
create table if not exists public.audit_log (
  id bigint generated always as identity primary key,
  created_at timestamptz not null default now(),
  username text not null,
  role text not null default '',
  action text not null,
  detail text not null default ''
);
alter table public.audit_log enable row level security;
-- Aucune policy publique : seule la clé service_role (secrets Streamlit) y accède.

-- Données métier persistées (transactions, factures, salariés, chantiers)
create table if not exists public.app_state (
  id text primary key,
  data jsonb not null,
  updated_at timestamptz not null default now(),
  updated_by text not null default ''
);
alter table public.app_state enable row level security;
grant select, insert, update on public.app_state to service_role;
grant select, insert on public.audit_log to service_role;
grant usage, select on sequence public.audit_log_id_seq to service_role;
