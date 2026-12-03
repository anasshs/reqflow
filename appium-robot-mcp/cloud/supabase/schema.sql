-- QA Intelligent hébergé : schéma de départ (phase 0, docs/HEBERGEMENT_VERCEL.md).
-- Organisation (client) → projets → applications ; la connaissance est un magasin de documents versionnés, comme la
-- base de l'atelier (atelier/domain/magasin.py) : collection + clé + document JSON + version, avec historique.
-- Row Level Security activée partout sans politique : seule la clé de service (API hébergée) lit et écrit ; les
-- politiques par organisation arrivent avec les comptes (phase 4).

create table if not exists organisations (
  id          text primary key,
  nom         text not null,
  cree_le     timestamptz not null default now()
);

create table if not exists projets (
  id              text primary key,
  organisation_id text not null references organisations(id) on delete cascade,
  nom             text not null,
  xray_projet     text not null default '',
  jira_projet     text not null default '',
  jira_url        text not null default '',
  cree_le         timestamptz not null default now()
);

create table if not exists applications (
  slug        text not null,
  projet_id   text not null references projets(id) on delete cascade,
  nom         text not null,
  type        text not null default 'mobile',
  plateformes text[] not null default '{}',
  version     text not null default '',
  config      jsonb not null default '{}'::jsonb,
  primary key (projet_id, slug)
);

create table if not exists documents (
  projet_id   text not null references projets(id) on delete cascade,
  collection  text not null,
  cle         text not null,
  doc         jsonb not null,
  version     integer not null default 1,
  modifie_le  timestamptz not null default now(),
  modifie_par text not null default '',
  primary key (projet_id, collection, cle)
);

create table if not exists documents_historique (
  id          bigint generated always as identity primary key,
  projet_id   text not null,
  collection  text not null,
  cle         text not null,
  version     integer not null,
  doc         jsonb,
  op          text not null,          -- ecriture | suppression
  date        timestamptz not null default now(),
  par         text not null default ''
);
create index if not exists documents_historique_cle on documents_historique (projet_id, collection, cle, version desc);

-- Postes appairés (connecteur) et téléphones qu'ils publient (phase 2)
create table if not exists postes (
  id              text primary key,
  organisation_id text not null references organisations(id) on delete cascade,
  nom             text not null,
  jeton_empreinte text not null,       -- SHA-256 du jeton remis au connecteur ; le jeton lui-même n'est jamais gardé
  vu_le           timestamptz
);

create table if not exists appareils (
  poste_id    text not null references postes(id) on delete cascade,
  udid        text not null,
  plateforme  text not null,
  modele      text not null default '',
  etat        text not null default 'connecte',
  vu_le       timestamptz not null default now(),
  primary key (poste_id, udid)
);

alter table organisations        enable row level security;
alter table projets              enable row level security;
alter table applications         enable row level security;
alter table documents            enable row level security;
alter table documents_historique enable row level security;
alter table postes               enable row level security;
alter table appareils            enable row level security;
