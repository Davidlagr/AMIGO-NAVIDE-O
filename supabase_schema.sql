-- Ejecuta este script una sola vez en Supabase -> SQL Editor -> New query.
-- Crea las tablas permanentes para el juego de Amigo Navideño Familiar.

create table if not exists public.participantes (
    id bigint generated always as identity primary key,
    nombre text not null,
    email text not null unique,
    creado_en timestamptz not null default now()
);

create table if not exists public.asignaciones (
    id bigint generated always as identity primary key,
    giver_id bigint not null unique references public.participantes(id) on delete cascade,
    receiver_id bigint not null unique references public.participantes(id) on delete cascade,
    correo_enviado boolean not null default false,
    enviado_en timestamptz,
    creado_en timestamptz not null default now(),
    constraint no_auto_asignacion check (giver_id <> receiver_id)
);

create table if not exists public.estado_sorteo (
    id integer primary key default 1 check (id = 1),
    ejecutado boolean not null default false,
    ejecutado_en timestamptz
);

insert into public.estado_sorteo (id, ejecutado)
values (1, false)
on conflict (id) do nothing;

-- Seguridad: activar Row Level Security (RLS) sin políticas públicas para anon.
-- La app y GitHub Actions se conectan usando la clave service_role en Secrets,
-- así nadie puede consultar las asignaciones desde el navegador.
alter table public.participantes enable row level security;
alter table public.asignaciones enable row level security;
alter table public.estado_sorteo enable row level security;
