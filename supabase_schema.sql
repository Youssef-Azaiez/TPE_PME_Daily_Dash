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
