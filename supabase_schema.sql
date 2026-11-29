-- Ejecuta este script en Supabase -> SQL Editor -> New query.
-- Es seguro ejecutarlo sobre tablas ya creadas (agrega columnas nuevas sin borrar datos).

create table if not exists public.participantes (
    id bigint generated always as identity primary key,
    nombre text not null,
    email text not null unique,
    gustos text not null default '',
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
    ejecutado_en timestamptz,
    nombre_evento text not null default 'Amigo Navideño en Familia',
    fecha_limite_registro timestamptz not null default '2026-12-07T23:59:59-05:00',
    fecha_sorteo timestamptz not null default '2026-12-08T00:15:00-05:00',
    reglas_juego text not null default ''
);

-- Migraciones seguras para instalaciones existentes
alter table public.participantes
    add column if not exists gustos text not null default '';

alter table public.estado_sorteo
    add column if not exists nombre_evento text not null default 'Amigo Navideño en Familia';
alter table public.estado_sorteo
    add column if not exists fecha_limite_registro timestamptz not null default '2026-12-07T23:59:59-05:00';
alter table public.estado_sorteo
    add column if not exists fecha_sorteo timestamptz not null default '2026-12-08T00:15:00-05:00';
alter table public.estado_sorteo
    add column if not exists reglas_juego text not null default '';

insert into public.estado_sorteo (id, ejecutado)
values (1, false)
on conflict (id) do nothing;

alter table public.participantes enable row level security;
alter table public.asignaciones enable row level security;
alter table public.estado_sorteo enable row level security;
