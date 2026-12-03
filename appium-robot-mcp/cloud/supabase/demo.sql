-- Données de démonstration (fictives) pour vérifier le socle hébergé : une organisation, un projet, une application.
-- Aucune donnée client : le site n'a pas encore de comptes (phase 4), tout ce qui est dans la base est lisible par l'API.
insert into organisations (id, nom) values ('demo', 'Démonstration')
  on conflict (id) do nothing;
insert into projets (id, organisation_id, nom, xray_projet) values ('demo', 'demo', 'Démo QA Intelligent', 'DEMO')
  on conflict (id) do nothing;
insert into applications (slug, projet_id, nom, type, plateformes, version)
  values ('banque-fictive', 'demo', 'Banque fictive', 'mobile', '{android,ios}', '1.0.0')
  on conflict (projet_id, slug) do nothing;
