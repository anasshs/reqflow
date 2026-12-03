-- QA Intelligent hébergé, phase 2 : appairage du connecteur et file des demandes relayées au poste
-- (atelier/domain/postes_heberges.py). À exécuter une fois après schema.sql, dans Supabase › SQL Editor.

create table if not exists appairages (
  code            text primary key,
  organisation_id text not null references organisations(id) on delete cascade,
  expire_le       timestamptz not null,
  poste_id        text,
  cree_le         timestamptz not null default now()
);

create table if not exists commandes (
  id            uuid primary key,
  poste_id      text not null references postes(id) on delete cascade,
  methode       text not null,
  chemin        text not null,
  corps         text not null default '',     -- base64
  type_contenu  text not null default '',
  etat          text not null default 'en_attente',   -- en_attente | prise | finie | abandonnee
  statut        integer,
  reponse_type  text,
  reponse       text,                          -- base64, effacée dès que la page l'a reçue
  cree_le       timestamptz not null default now(),
  pris_le       timestamptz,
  fini_le       timestamptz
);
create index if not exists commandes_file on commandes (poste_id, etat, cree_le);

alter table appairages enable row level security;
alter table commandes  enable row level security;
