# Brief : Foot TV, version application dynamique (VPS OVHcloud)

> Document destiné à un nouveau chat de développement. Il contient le contexte, l'état actuel, les objectifs, l'architecture cible, toutes les corrections identifiées et un plan par phases. **Lire en entier, puis analyser le code existant avant d'écrire quoi que ce soit.** Poser les questions de la section 12 avant de commencer la phase 1.

---

## 1. Contexte et objectif

**Foot TV** est un guide TV des matchs de football de 34 clubs européens (France, Angleterre, Espagne, Allemagne, Italie). Pour chaque match, il indique les chaînes de diffusion dans 4 pays (FR, UK, ES, IT) et, pour la Ligue des champions, aux États-Unis (US), avec l'heure locale de chaque pays. Il affiche aussi le score et les buteurs des matchs terminés.

Aujourd'hui c'est un **site statique** (GitHub Pages) alimenté par un script Python lancé toutes les heures. **Objectif : en faire une vraie application dynamique**, hébergée sur un **VPS OVHcloud**, avec scores quasi temps réel, rafraîchissement automatique, données fiables, installation en PWA et, en option, notifications push.

Repo : `E:\_dev\ai\perso\foot-tv-webapp` (GitHub `Bo-Abe/foot-tv`, branche `main`). Un fichier `CNAME` existe à la racine : domaine actuel `foot-tv.sabaibo.com`, à faire pointer vers le VPS en fin de projet.

Le projet vit dans un dossier de l'agence « Bo Design » dont le `CLAUDE.md` impose une stack et des règles (voir section 5). Les appliquer, sauf décision contraire du propriétaire (voir questions, section 12).

---

## 2. État actuel (à lire avant de coder)

### Fichiers
| Fichier | Rôle |
|---|---|
| `docs/index.html` | Toute l'interface : HTML + CSS + JS dans un seul fichier (~25 Ko), sans dépendance ni build |
| `docs/data.json` | Données générées (matchs, chaînes, scores). Ne pas éditer à la main |
| `docs/manifest.json` | Manifest PWA minimal (nom, couleurs). Pas d'icônes ni de service worker |
| `update.py` | Script Python : récupère les matchs, les chaînes, les scores et les buteurs, écrit `docs/data.json` |
| `config.json` | Clubs (id, nom pour l'API, nom affiché), compétitions et chaînes habituelles par pays, adresses des programmes TV (EPG), regex des chaînes sport |
| `extras.json` | Matchs de coupes nationales saisis **à la main** (sans score) |
| `.github/workflows/update.yml` | Cron horaire (`17 * * * *`) + push + manuel ; commite `docs/data.json` |
| `LISEZMOI.md` | Mode d'emploi du dépôt actuel |

### Sources de données
- **Matchs, scores, buteurs** : API football-data.org v4, en-tête `X-Auth-Token`, variable d'environnement `FOOTBALL_DATA_TOKEN`. Compétitions : `PL`, `PD`, `BL1`, `FL1`, `SA`, `CL`. **Plan actuel du propriétaire : Free (0 €)** = 12 compétitions, **scores différés**, **calendriers différés**, classements, 10 appels/minute. **Confirmé : pas de buteurs** (pas de détail des buts sur ce plan). Conséquence : le temps réel promis par ce brief (scores à 60 s) **n'est pas atteignable avec ce plan** ; il faut un plan payant ou un autre fournisseur (voir questions).
  - Liste : `GET /v4/competitions/{code}/matches?dateFrom=&dateTo=`
  - Détail (buteurs) : `GET /v4/matches/{id}`, champ `goals[]` (`minute`, `injuryTime`, `type` `PENALTY`/`OWN`, `team.id`, `scorer.name`). **Non disponible sur le plan Free du propriétaire.** Le code actuel a ce chemin désactivé (`"goals": false` dans `config.json`) et n'affiche que le score ; l'interface n'affiche un message « buteurs non disponibles » que si des buteurs existent pour d'autres matchs.
- **Chaînes habituelles** : `config.json` > `competitions.<code>.<pays>`.
- **Chaînes confirmées** : programmes TV XMLTV (`epgshare01.online`, fichiers `epg_ripper_FR1|UK1|ES1|IT1.xml.gz`). Un match est « confirmé » (✓) si une chaîne sport diffuse un programme dont le titre contient les deux équipes (via alias) à ±45 minutes du coup d'envoi. **Source non officielle ; l'adresse italienne `IT1` n'a jamais été vérifiée.**
- **Coupes** : `extras.json`, à la main.

### Forme d'un match dans `data.json`
```json
{
  "utc": "2026-12-14T19:45:00Z",
  "timeTbc": false,
  "match": "Atalanta – Genoa",
  "teams": ["ata"],
  "comp": "Serie A",
  "fr": ["DAZN ou beIN SPORTS"], "uk": ["..."], "es": ["DAZN"], "it": ["DAZN 1"], "us": [],
  "blackout": false,
  "confirmed": ["it"],
  "status": "FINISHED", "score": [2, 1],
  "goals": [{"t": 0, "p": "Nom", "min": "45+2", "k": "pen"}]
}
```
`teams` = identifiants des clubs suivis qui jouent ce match. `t` = 0 domicile, 1 extérieur. `k` = `pen` ou `og`. `blackout` = règle britannique du samedi 15 h (pas de direct TV au Royaume-Uni, uniquement `PL`).

### Clubs suivis (`config.json`)
- France : `psg om lyo rcl mon lil nic`
- Angleterre : `ars mun mci liv che tot new avl`
- Espagne : `rma atm bar sev ath vil rso`
- Allemagne : `bay bvb b04 rbl sge`
- Italie : `int mil juv nap rom laz ata`

La reconnaissance se fait par **sous-chaîne du nom** renvoyé par l'API (`"Monaco" in "AS Monaco FC"`). Fragile, voir section 6.3. Les noms des 22 clubs ajoutés ont été écrits de mémoire et **n'ont jamais été validés sur des données réelles**.

### Comportements de l'interface à conserver
- **Onglets** : « Championnat » et « 🏆 Ligue des champions » (ce dernier ajoute une ligne **US** : CBS Sports Golazo Network, CBS Global Network, heure de New York).
- **Période** : Jour / Semaine / Mois, avec flèches (jour jusqu'à +30, semaine jusqu'à +4). **Défaut : Jour, Par championnat, toutes les équipes.**
- **Affichage** : « Par heure » (tous matchs du jour classés par heure) ou « Par championnat » (jour, puis un sous-titre par championnat).
- **Équipes** : sélection repliable (masquée par défaut), groupée par pays, bouton de pays qui coche tout le pays, chevron qui replie le groupe.
- **Chaînes TV** : boutons FR / UK / ES / IT (+ US dans l'onglet Ligue des champions) pour masquer ou afficher les lignes.
- **Carte de match** : en-tête (compétition + « 21:00 votre heure », heure du fuseau de l'appareil), équipes face à face avec « VS » ou score, buteurs sous chaque équipe, puis une ligne unique qui s'écoule : drapeau suivi de ses chaînes, pays après pays, retour à la ligne automatique. Survol (souris) ou toucher (mobile) d'un drapeau ou d'une chaîne = bulle avec l'heure locale du pays. Aucune heure affichée à côté du drapeau.
- **Barre de jour collante** (jaune « AUJOURD'HUI », verte sinon) et date du jour en grand dans l'en-tête.
- **URL partageable** (à conserver, c'est une fonctionnalité demandée) : `?equipes=psg,om&onglet=ldc&tri=heure&vue=semaine|mois&jour=2&sem=1&pays=fr,uk`. Défauts omis de l'URL. Les anciens liens (`vue=jour`, `tri=championnat`) restent valides.
- **Bouton Partager** : `navigator.share`, sinon copie du lien.
- Matchs terminés estompés ; matchs en cours : score rouge + « EN DIRECT ».
- Thème « foot » : bandeau de pelouse rayée, drapeaux dessinés en CSS (les emojis drapeaux ne s'affichent pas sous Windows), mode sombre automatique, `prefers-reduced-motion` respecté.

---

## 3. Architecture cible

### Principes
- **Une seule application** déployée sur un VPS OVHcloud, derrière HTTPS, qui sert l'interface **et** l'API.
- **Les clés API ne quittent jamais le serveur.** Le navigateur n'appelle que l'API de l'application.
- **Un cache serveur partagé** protège la limite de 10 appels/minute : peu importe le nombre de visiteurs, le serveur interroge le fournisseur à son rythme.
- **Fournisseur de données remplaçable** derrière une interface (`MatchProvider`), pour pouvoir passer à API-Football (plan gratuit : 100 appels/jour) ou autre si football-data.org ne convient pas (légal, buteurs, temps réel).
- Tout est stocké en **UTC** ; le client formate l'heure avec `Intl` dans le fuseau voulu.

### Stack (alignée sur `CLAUDE.md`)
- **Frontend** : React 18 + Vite + TypeScript strict, React Router, Tailwind CSS, Zod. Composants fonctionnels, named exports, lazy-load des routes.
- **Backend** : Node.js + Express + TypeScript strict, API préfixée `/api/v1/`, format de réponse `{ data, error: { code, message } }`.
- **Base** : PostgreSQL, migrations append-only avec `down`, index sur les clés étrangères et colonnes filtrées.
- **Partagé** : `/src/shared` (types, schémas Zod) utilisé par le client et le serveur.
- **Tests** : Vitest (unitaires), Playwright (E2E), base de test réelle pour les routes.
- **Qualité** : ESLint + Prettier, `npm run typecheck`, conventional commits.
- **Temps réel** : **Server-Sent Events** (`GET /api/v1/stream`) pour pousser scores et statuts aux pages ouvertes. Plus simple que WebSocket pour du flux serveur → client ; repli sur le polling toutes les 30 à 60 s si SSE indisponible.
- **Notifications (phase 4, optionnelle)** : Web Push (VAPID) + service worker.

### Déploiement sur VPS OVHcloud
- VPS Ubuntu LTS, accès SSH par clé uniquement, root désactivé, `ufw` (22/80/443), `fail2ban`, `unattended-upgrades`.
- **Docker Compose** : services `app` (Node), `db` (PostgreSQL, volume persistant), `caddy` (reverse proxy + HTTPS Let's Encrypt automatique). Aucun port de base exposé publiquement.
- Variables d'environnement dans un `.env` **non commité** ; fournir un `.env.example` avec des placeholders (`FOOTBALL_DATA_TOKEN`, `DATABASE_URL`, `VAPID_*`, `PUBLIC_URL`, `CORS_ORIGINS`…).
- Sauvegardes `pg_dump` quotidiennes avec rétention et **test de restauration**.
- Santé : `GET /api/v1/health` (app + base + fraîcheur des données), supervision externe (UptimeRobot ou équivalent), journaux structurés (`pino`) sans donnée sensible.
- CI/CD GitHub Actions : lint, typecheck, tests, build de l'image, déploiement par SSH ou registre ; **jamais de push direct sur `main`**, tout passe par merge request (règle de l'agence).
- Migration DNS : le domaine du `CNAME` actuel doit pointer vers le VPS en fin de projet ; garder GitHub Pages en secours jusqu'à validation.

---

## 4. Modèle de données (proposition à valider)

Toutes les dates en `timestamptz` UTC.

- `clubs` : `id` (ex. `psg`), `country`, `provider_name_match` (texte de reconnaissance), `display_name`, `aliases[]`.
- `competitions` : `code` (`PL`…), `name`, `provider_code`.
- `channel_defaults` : `competition_code`, `country`, `channels[]` (chaînes habituelles).
- `matches` : `id`, `provider_id` (unique), `kickoff_utc`, `status`, `tbc`, `home_name`, `away_name`, `home_club_id?`, `away_club_id?`, `competition_code`, `score_home?`, `score_away?`, `blackout`, `updated_at`.
- `match_clubs` : lien match ↔ clubs suivis (index sur `club_id`).
- `goals` : `match_id`, `team_side` (0/1), `scorer`, `minute`, `kind` (`pen`/`og`/null).
- `broadcasts` : `match_id`, `country`, `channel`, `confirmed` (bool), `epg_start_utc?`. Permet une **vraie heure par chaîne** (aujourd'hui l'heure de la bulle est celle du coup d'envoi, car les données ne gardent pas l'heure du programme).
- `manual_matches` (ou drapeau sur `matches`) pour les coupes saisies à la main, avec un petit écran ou une route d'administration protégée.
- `push_subscriptions` (phase 4) : `endpoint`, clés, `club_ids[]`, `created_at`. Donnée personnelle : voir section 8.

Les matchs sont des données éphémères : suppression physique des matchs de plus de N jours (il n'y a pas de donnée utilisateur à protéger par soft-delete tant qu'il n'y a pas de comptes).

### Tâches de fond (`/server/jobs`)
| Tâche | Fréquence | Détail |
|---|---|---|
| Synchro calendrier | toutes les 3 à 6 h | 6 compétitions, fenêtre veille → +31 jours, upsert |
| Enrichissement chaînes (EPG) | toutes les 3 à 6 h | télécharger, parser le XMLTV en flux (fichiers de plusieurs Mo), recouper avec les matchs |
| Scores en direct | 30 à 60 s **seulement** quand un match est dans sa fenêtre (coup d'envoi − 15 min → + 3 h), sinon pause | une seule requête par compétition concernée ; respecter 10 appels/min avec une file |
| Buteurs | après passage en `FINISHED`, puis une relecture 15 min plus tard | 1 appel par match, plafonné, avec cache en base |
| Nettoyage | quotidien | anciens matchs, sessions éventuelles |

Chaque tâche : délais d'attente, reprise avec backoff, **l'échec d'une source ne doit jamais effacer des données valides** (comportement actuel à conserver : en cas d'erreur, l'ancien état reste).

---

## 5. Règles du `CLAUDE.md` de l'agence à respecter

- TypeScript strict, pas de `any`, pas de `@ts-ignore`, `async/await`, erreurs typées, imports groupés.
- Validation Zod de toute entrée, **côté serveur obligatoire**. SQL paramétré uniquement.
- `helmet` actif (CSP, HSTS, X-Frame-Options), CORS en allowlist (jamais `*` en production), rate limiting sur tous les endpoints publics.
- Jamais de secret en dur ni dans Git ; jamais de stack trace en production ; journaux sans donnée sensible.
- Si des comptes sont ajoutés : JWT en cookie httpOnly secure (jamais `localStorage`), bcrypt cost ≥ 12, vérification d'authentification **et** d'autorisation sur chaque route.
- Pagination sur les listes, N+1 interdit, `React.lazy` pour les routes, Error Boundaries par fonctionnalité.
- HTML sémantique, navigation clavier, `alt`, `label` associés, contraste WCAG AA (4,5:1).
- Tests : nommage `should … when …`, fixtures/factories, tests indépendants.
- Avant commit : `npm run typecheck`, `npm run lint`, `npm run test`, vérification visuelle Chrome + Firefox si l'interface change.
- Ne jamais supprimer ni affaiblir un test, un middleware de sécurité, ni modifier une migration déjà appliquée ; **ne pas ajouter de dépendance sans en justifier le besoin et vérifier qu'elle est maintenue**.

---

## 6. Corrections et améliorations à implémenter

Toutes viennent de la revue de la page actuelle. Elles sont à intégrer dans la nouvelle application (certaines n'existent que parce que l'architecture actuelle est statique).

### 6.1 À corriger en priorité
1. **Filtres trop volumineux sur mobile** : environ 300 px avant le premier match. Regrouper dans un bouton « Filtres » qui se déplie, ou garder une seule ligne (Jour/Semaine/Mois + flèches) et ranger Affichage et Chaînes TV dans le panneau. Le premier match doit être visible sans défiler sur un écran de 375 × 667.
2. **Redessin complet chaque minute** : l'ancienne page reconstruit toute la liste, ce qui ferme la bulle d'heure ouverte et fait perdre le focus clavier. Mettre à jour uniquement ce qui change (heure courante, statut, score), sans reconstruire les cartes.
3. **Données jamais rafraîchies** : une page ouverte ne rechargeait jamais les données. Avec SSE/polling, les scores et statuts doivent se mettre à jour seuls, avec un indicateur discret « mis à jour à HH:MM » et une alerte si le flux est coupé.
4. **Jour sans match ou tous terminés** : à 23 h la vue par défaut montre une liste de matchs terminés estompés. Proposer : saut automatique vers le prochain jour avec des matchs (avec message), matchs terminés placés après les matchs à venir ou repliables, et un bouton **« Aujourd'hui »** pour revenir après avoir navigué.

### 6.2 Confort et accessibilité
- **Découvrabilité** de la bulle d'heure : ajouter une aide visible (icône ou courte phrase) indiquant « survolez ou touchez un drapeau ou une chaîne pour l'heure locale ».
- **Clavier** : actuellement chaque drapeau et chaque chaîne est un arrêt de tabulation (des dizaines par carte). Regrouper par pays (un arrêt par pays, bulle au focus), utiliser `role`/`aria` corrects et un **vrai composant d'infobulle** accessible (ouverture au focus, fermeture avec Échap, `aria-describedby`).
- **Contraste** : vérifier WCAG AA sur le texte sombre sur jaune (`#ffd23f`), sur le vert, sur les pastilles de chaînes et sur tous les éléments en mode sombre. Corriger les couleurs qui échouent.
- **Lecteurs d'écran** : le score, le statut et l'heure doivent être annoncés dans une phrase complète (« Atalanta 2, Genoa 1, terminé »). Les barres de jour sont des titres.
- **Recherche de club** dans le sélecteur d'équipes (champ de filtre) ; **« Mes équipes »** mémorisées localement comme choix explicite, **sans** changer le défaut « toutes les équipes ».
- **Navigation au geste** : glisser horizontalement pour passer au jour précédent ou suivant.
- États de chargement (squelettes), d'erreur et hors-ligne explicites.
- Tester sur de vrais appareils (iOS Safari, Android Chrome) : **jamais validé sur mobile réel** jusqu'ici.

### 6.3 Fiabilité des données
- **Chaînes probables vs confirmées** : aujourd'hui seul un « ✓ » les distingue. Rendre la différence évidente (chaîne probable en pointillés ou plus pâle, légende visible).
- **Reconnaissance des clubs** : remplacer la recherche par sous-chaîne par une **table d'identifiants fournisseur** (`provider_team_id`) pour les 34 clubs. À l'initialisation, interroger l'API pour récupérer les identifiants réels et **vérifier que chacun des 34 clubs est résolu** ; échouer bruyamment sinon. Écrire les tests avec des noms réels (« Nice » ne doit pas matcher un autre club, etc.).
- **Coupes nationales** (Coupe de France, FA Cup, Carabao Cup, Coupe intercontinentale…) : saisies à la main dans `extras.json`, sans score, donc elles vieilliront. Chercher une source automatique (selon le fournisseur retenu), sinon prévoir une **interface d'administration** protégée pour les saisir et les corriger. Évaluer l'ajout de la **Ligue Europa** et de la Ligue Conférence, qui sont absentes.
- **Buteurs** : **indisponibles sur le plan Free actuel** (confirmé par le propriétaire). Ne pas promettre cette fonction tant qu'un plan ou un fournisseur qui les donne n'est pas choisi ; le dire à l'utilisateur dans l'interface. Les scores sont aussi **différés** sur ce plan : afficher « en cours » plutôt que « en direct » et mentionner le différé.
- **Statut « terminé »** : ne plus deviner à « coup d'envoi + 2 h » ; utiliser le statut du fournisseur et gérer prolongations, tirs au but, reports, matchs suspendus, scores corrigés après coup.
- **Heure par chaîne** : stocker l'heure réelle du programme EPG quand elle existe (`broadcasts.epg_start_utc`) et l'afficher dans la bulle de la chaîne ; sinon, utiliser le coup d'envoi.
- **Adresses EPG** : vérifier celles des 4 pays (surtout l'italienne `IT1`), prévoir un repli si une source tombe, et surveiller la fraîcheur.
- **Chaînes habituelles** (`config.json`) : elles ont été écrites de mémoire (par exemple Serie A : « DAZN ou beIN SPORTS » en France, « Premier Sports ou TNT Sports » au Royaume-Uni, « DAZN » en Espagne ; chaînes CBS pour les États-Unis reprises telles que données par le propriétaire). **Les vérifier une à une** et les rendre modifiables sans déploiement (table `channel_defaults`).
- **Historique git** : l'ancienne méthode créait 24 commits par jour. Dans la nouvelle architecture les données vivent en base, plus dans Git.

### 6.4 Partage et installation
- **Balises Open Graph et Twitter Card** (`og:title`, `og:description`, `og:image`, `og:url`) pour que les liens collés dans WhatsApp, Messenger, iMessage aient un aperçu. Idéalement une **image générée côté serveur** reflétant les équipes présélectionnées du lien.
- **PWA complète** : `manifest.json` avec icônes (192, 512, maskable), `theme_color` aligné sur la page (`#0c5c33`, le manifest actuel a `#146c43`), `background_color`, `start_url`, `display: standalone`, **service worker** (mise en cache de l'interface, dernières données consultables hors ligne avec mention « données du HH:MM »), invite d'installation.
- Mettre à jour la balise `claude:search` / la description de la page, devenue périmée (elle ne parle ni d'Italie ni de Ligue des champions).
- Les liens existants (`?equipes=…`) doivent continuer de fonctionner.

### 6.5 Légal et conformité
À traiter **avant la mise en production publique** :
- **Conditions d'utilisation de football-data.org** : l'offre gratuite autorise-t-elle la redistribution des données sur un site public avec nom de domaine ? Exige-t-elle une attribution ? Lire les conditions, ne pas supposer. Si c'est incompatible, passer à un plan payant ou à un autre fournisseur (API-Football, etc.) via l'interface `MatchProvider`.
- **Programmes TV (`epgshare01.online`)** : source non officielle, droits et pérennité incertains. Évaluer l'usage, prévoir une alternative ou limiter à un usage privé.
- **Noms de chaînes, logos, drapeaux** : n'utiliser que du texte et des drapeaux dessinés ; pas de logos de clubs ni de chaînes sans droit.
- **Mentions légales**, attribution des sources (« Données : football-data.org »), page de confidentialité.
- **RGPD** : aucun cookie de suivi par défaut. Si les notifications push sont ajoutées, les abonnements sont des données personnelles : consentement explicite, désabonnement, suppression, durée de conservation, mention dans la politique de confidentialité.
- Aucun secret dans le dépôt (le jeton `FOOTBALL_DATA_TOKEN` n'a jamais été commité : le conserver ainsi).

---

## 7. Plan par phases (livrer et valider à chaque étape)

**Phase 0 : analyse (aucun code)**
- Lire le code existant, le comparer à ce brief, lister les écarts et risques.
- Répondre aux questions de la section 12 avec le propriétaire.
- Vérifier avec une vraie clé API : **mesurer le différé réel des scores du plan Free** (buteurs déjà confirmés absents), noms exacts des 34 clubs (`python update.py --check`).
- Produire un court document d'architecture dans `documentation/` (**pas dans `docs/`** : ce dossier est publié tel quel par GitHub Pages tant que l'ancien site tourne) et le faire valider.

**Phase 1 : socle et données**
- Squelette `client` / `server` / `shared`, Docker Compose, CI, `.env.example`, migrations, `GET /api/v1/health`.
- `MatchProvider` + implémentation football-data.org + synchro calendrier, table des clubs résolue par identifiants.
- API : `GET /api/v1/matches?from&to&clubs&competition`, `GET /api/v1/clubs`, `GET /api/v1/competitions`, validation Zod, pagination, rate limiting.
- Import initial depuis `docs/data.json` et `extras.json` pour ne pas perdre l'existant.
- Tests unitaires (reconnaissance des clubs, normalisation des statuts, calcul des fenêtres) et d'intégration (routes avec base de test).

**Phase 2 : interface et corrections prioritaires**
- Porter l'interface en React en conservant **tous** les comportements de la section 2.
- Corrections 6.1 (filtres, rafraîchissement ciblé, jour vide, bouton Aujourd'hui) et 6.2 (accessibilité, recherche, gestes).
- Tests E2E Playwright des parcours : ouverture par défaut, changement de période/affichage, sélection d'équipes, lien partagé, bulle d'heure au clavier et au toucher.

**Phase 3 : dynamique**
- Tâches de fond (section 4), enrichissement EPG avec heure par chaîne, buteurs.
- SSE `GET /api/v1/stream` + repli en polling, indicateur de fraîcheur, gestion de la déconnexion.
- Fiabilité 6.3 (statuts, coupes, administration, chaînes modifiables).

**Phase 4 : installation, partage, notifications (optionnelle)**
- PWA complète, Open Graph + image de partage (6.4).
- Notifications push (coup d'envoi, but, fin) par club favori, avec consentement et désabonnement (6.5).

**Phase 5 : production**
- Durcissement du VPS, sauvegardes et test de restauration, supervision, HTTPS, en-têtes de sécurité, `npm audit`.
- Revue légale (6.5) terminée avant l'ouverture publique.
- Migration DNS, période de double publication avec GitHub Pages, puis arrêt de l'ancien workflow `update.yml`.

---

## 8. Critères d'acceptation globaux

- La page par défaut affiche **les matchs du jour, par championnat, toutes équipes**, avec la date du jour en grand et la barre de jour visible au défilement.
- Un score change dans les **60 s** suivant sa mise à jour chez le fournisseur, sans recharger la page.
- Aucun appel au fournisseur ne dépasse **10 par minute**, quel que soit le nombre de visiteurs (test de charge simple).
- Une source en panne (API, EPG) **ne vide ni ne casse** l'affichage : les dernières données valides restent, avec un indicateur de fraîcheur.
- Les 34 clubs sont résolus par identifiant ; un test échoue si un club n'est plus reconnu.
- Score Lighthouse mobile : Performance, Accessibilité et PWA ≥ 90 ; aucun échec de contraste WCAG AA.
- Parcours clavier complet et lecteur d'écran validés ; test sur iOS Safari et Android Chrome réels.
- Les anciens liens partagés fonctionnent.
- Les points de la section 6.5 sont résolus et documentés **avant** l'ouverture publique.
- `npm run typecheck`, `lint`, `test`, `test:e2e` et `npm audit` (critical/high) sont verts en CI.

---

## 9. Pièges connus

- La limite de **10 appels/minute** de l'offre gratuite se dépasse vite : 6 compétitions + un appel de détail par match terminé. Prévoir une file et un cache, jamais d'appel déclenché directement par un visiteur.
- Le fuseau d'affichage de « votre heure » est celui de l'**appareil du visiteur** ; les heures par pays utilisent `Europe/Paris`, `Europe/London`, `Europe/Madrid`, `Europe/Rome`, `America/New_York`. Ne jamais stocker d'heure locale.
- Sur Windows, les emojis drapeaux ne s'affichent pas : garder les drapeaux dessinés en CSS/SVG.
- Le blackout britannique (samedi 15 h, `PL` uniquement) retire les chaînes UK ; il se calcule à l'heure de Londres.
- Les programmes XMLTV sont volumineux et l'appariement titre ↔ équipes dépend d'alias : tester avec des cas réels (accents, abréviations, « Man Utd », « PSG »).
- Une page ouverte en arrière-plan sur mobile peut rater des événements SSE : à la reprise, resynchroniser.

---

## 10. Livrables attendus

- Code `client`, `server`, `shared`, migrations, `docker-compose.yml`, `Caddyfile`, `.env.example`.
- Tests unitaires, d'intégration et E2E, CI verte.
- `documentation/` (pas `docs/`, voir phase 0) : architecture, spécification API (méthode, chemin, corps, réponse, authentification), runbook (déploiement, sauvegarde/restauration, rotation du jeton, incident), page légale.
- Un `README` à jour. Mettre à jour ou remplacer `LISEZMOI.md`.

---

## 11. Méthode de travail demandée

1. Commencer par la **phase 0** et présenter l'analyse avant de coder.
2. Travailler par petites étapes, un changement logique par commit (conventional commits), branches `feature/…`, jamais de push direct sur `main`.
3. Après chaque phase, résumer ce qui est fait, ce qui n'est **pas** vérifié (en particulier : « non testé sur appareil réel ») et ce qui reste.
4. Ne pas affirmer qu'un point est vérifié sans l'avoir exécuté : lancer les commandes, montrer les résultats.
5. Toute donnée écrite de mémoire (noms de clubs, chaînes) est à considérer comme **non fiable** tant qu'elle n'a pas été confrontée à une source réelle.

---

## 12. Questions à poser au propriétaire avant de commencer

1. **Public visé** : usage familial, ou ouverture publique ? Cela décide de l'importance de la section 6.5 (légal) et de la charge à prévoir.
2. **Comptes utilisateurs** : nécessaires (favoris synchronisés entre appareils, notifications par compte) ou la mémorisation locale suffit-elle ? Sans comptes, l'application reste beaucoup plus simple.
3. **Fournisseur de données** : le plan Free de football-data.org a des **scores différés et pas de buteurs** (confirmé). Accepte-t-on un plan payant ou un autre fournisseur (API-Football, etc.) pour avoir le temps réel et les buteurs ? Budget mensuel ? Sans cela, la version dynamique n'apporte que le rafraîchissement automatique et l'hébergement VPS, pas de vrai temps réel.
4. **Notifications push** : voulues dès la première version, ou plus tard ?
5. **Hébergement** : quel VPS OVHcloud (taille, région) ? Un domaine est-il déjà prêt (le `CNAME` actuel) ? Qui gère le DNS ?
6. **Stack** : appliquer strictement la stack de l'agence (React/Express/PostgreSQL, ce brief) ou préférer une solution plus légère (par exemple un seul service Node avec SQLite) ? Décision à prendre avant la phase 1.
7. **Coupes** : saisie manuelle via une interface d'administration acceptable, ou source automatique exigée ?
8. **Périmètre des clubs** : la liste de 34 clubs est-elle définitive ? Veut-on pouvoir en ajouter depuis une interface ?
9. **Workflow de l'agence** (merge request, QA, validation du stakeholder) : s'applique-t-il à ce projet personnel, ou peut-on travailler plus directement ?
