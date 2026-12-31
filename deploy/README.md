# Déployer Foot TV sur le VPS

Foot TV tourne en conteneurs à côté de bomberarena et de Carbureo. Il n'a pas
de porte d'entrée à lui : le Caddy de bomberarena, qui tient déjà les ports 80
et 443 et le HTTPS, sert aussi `foot.sabaibo.com`.

```
Internet ─443─► caddy de bomberarena ─(réseau edge)─► foot-tv-web:8080 ◄─ volume donnees
                                       timer systemd ─► maj ──────────────┤  data.json (chaque heure)
                                       service permanent  direct ─────────┘  live.json (pendant les matchs)
```

- **`web`** : nginx, sert `docs/`. Il lit `data.json` dans le volume `donnees`, pas dans l'image : un déploiement n'écrase donc pas les données.
- **`maj`** : lance `update.py` (API football-data.org + programmes TV) et remplace `data.json` dans ce volume. Le timer systemd le lance toutes les heures, comme l'ancien cron GitHub. Il calcule aussi le classement (rang sur les cartes, et tableaux complets dans l'onglet « Classements »), la forme, les face-à-face et écrit l'agenda (`ics/`, un flux par club, tous les clubs des championnats) dans le même volume. Un passage dure environ 2 minutes (limite de 10 appels par minute de l'API). Si l'API est en erreur, le script s'arrête avant d'écrire : l'ancien fichier reste servi.
- **`direct`** : service permanent (`direct.py`) qui suit les matchs de vos clubs pendant leur déroulement, via l'API publique d'**ESPN** : score et minute, buteurs, cartons, remplacements, compositions d'équipes. Il tient aussi le calendrier des coupes et de la Ligue Europa (`coupes.json`, toutes les 6 h). Il dort tant qu'aucun match n'est dans sa fenêtre (75 min avant le coup d'envoi jusqu'à 3 h 30 après) et interroge ESPN toutes les 2 min pendant. Il écrit `live.json`, que la page relit chaque minute.
- Les trois tournent sans privilèges, système de fichiers en lecture seule, sans port public.

> **⚠ Ne lancez jamais `docker compose down -v`** dans `~/foot-tv`, ni
> `docker volume prune` : le `-v` supprime le volume `donnees`. (Ici ce n'est
> pas grave : `maj` le reconstruit en une exécution. Mais autant ne pas
> prendre l'habitude.)

| Fichier | Rôle |
|---|---|
| `compose.yaml` (racine) | le site et la mise à jour |
| `Dockerfile` (racine) | les images `site` (nginx) et `maj` (python) |
| `deploy/nginx.conf` | la configuration de nginx |
| `deploy/foot-tv.caddy` | la configuration du site pour le Caddy de bomberarena |
| `direct.py` | scores, buteurs, cartons, remplacements et compositions en direct ; calendrier des coupes (ESPN) |
| `ics.py` | l'agenda : un fichier `.ics` par match et par club |
| `tests/` | `python -m unittest discover tests` : sans réseau (3 tests demandent la base des fuseaux horaires : sous Windows, lancez-les dans un conteneur : `docker run --rm -v "${PWD}:/app" -w /app python:3.12-slim python -m unittest discover tests`) |
| `deploy/deployer.sh` | met `main` en ligne |
| `deploy/foot-tv-maj.{service,timer}` | la mise à jour horaire |

Les commandes s'exécutent **sur le VPS**, connecté en `ubuntu`.

## 1. Le code

Le dépôt `Bo-Abe/foot-tv` est **public** : pas de clé de déploiement.

```
git clone https://github.com/Bo-Abe/foot-tv.git ~/foot-tv
```

## 2. La clé de l'API

La clé gratuite se trouve sur https://www.football-data.org, page **Account**. C'est la même que celle du secret GitHub `FOOTBALL_DATA_TOKEN` (GitHub ne la réaffiche pas). Saisissez-la vous-même dans le fichier : elle ne doit apparaître ni dans un chat ni dans le dépôt.

```
cd ~/foot-tv && [ ! -e .env ] && install -m 600 /dev/null .env && cp .env.example .env && chmod 600 .env && nano .env
```

## 3. Construire et démarrer

```
~/foot-tv/deploy/deployer.sh
```

Le script construit les deux images, démarre le site, puis lance une première mise à jour. À la fin : `OK : <commit> en ligne`.

Vérification **avant** de toucher au DNS, sur le VPS :

```
cd ~/foot-tv && docker compose ps
curl -s http://127.0.0.1:18080/data.json | head -c 300
```

`web` doit être `healthy`, et le JSON commence par `"updated"` avec la date du jour.

## 4. La mise à jour horaire

```
sudo cp ~/foot-tv/deploy/foot-tv-maj.service ~/foot-tv/deploy/foot-tv-maj.timer /etc/systemd/system/
sudo systemctl daemon-reload
sudo systemctl enable --now foot-tv-maj.timer
systemctl list-timers foot-tv-maj.timer
```

Pour la lancer tout de suite et lire le résultat :

```
sudo systemctl start foot-tv-maj.service
journalctl -u foot-tv-maj.service -n 20 --no-pager
```

## 5. Le DNS (chez OVH)

Aujourd'hui `foot` est un **CNAME** vers `bo-abe.github.io`. Un CNAME ne peut pas cohabiter avec un A : il faut le **supprimer**, puis ajouter les deux adresses du VPS (les mêmes que pour Carbureo).

| Type | Sous-domaine | Cible |
|---|---|---|
| ~~CNAME~~ | ~~foot~~ | ~~bo-abe.github.io.~~ à supprimer |
| A | foot | `167.114.185.54` |
| AAAA | foot | `2607:5300:205:200::1:8f2` |

Vérifiez que le changement est vu (la durée de vie actuelle est de 1 h) :

```
dig +short foot.sabaibo.com A
```

Il doit répondre `167.114.185.54`. En attendant, l'ancien site GitHub Pages continue de répondre à ceux dont le DNS n'a pas encore changé.

## 6. Brancher Caddy (une fois le DNS en place)

```
sudo cp ~/foot-tv/deploy/foot-tv.caddy /etc/caddy-sites/foot-tv.caddy
cd ~/bomb-arena && docker compose up -d --force-recreate caddy
```

⚠ Comme à chaque fois, recréer le Caddy coupe quelques secondes les parties de bomberarena en cours.

## 7. Vérifier de l'extérieur

```
curl -sI https://foot.sabaibo.com/ | head -8
```

`HTTP/2 200` et `via: 1.1 Caddy` : c'est le VPS qui répond (GitHub Pages répondrait `server: GitHub.com`). Ouvrez ensuite le site sur le téléphone ; un site déjà installé sur l'écran d'accueil garde son service worker et se met à jour tout seul.

## 8. Couper l'ancien dispositif (après quelques jours de recul)

Tant que ce n'est pas fait, GitHub continue de régénérer `data.json` toutes les heures et de le pousser dans le dépôt, pour rien.

1. GitHub → dépôt `foot-tv` → **Actions** → « Mise à jour des matchs » → `…` → **Disable workflow**.
2. **Settings → Pages** : retirez le domaine personnalisé, ou désactivez Pages.
3. **Settings → Secrets and variables → Actions** : supprimez `FOOTBALL_DATA_TOKEN` (la clé reste valable, elle est dans `~/foot-tv/.env`).

## Le direct (ESPN)

ESPN n'offre pas d'API officielle : `direct.py` utilise ses adresses publiques non documentées, qui peuvent changer sans préavis. C'est un **complément** : si ESPN ne répond plus, le site continue avec `data.json` (football-data.org), seuls le direct et les compositions disparaissent. Pour un usage familial et peu de requêtes (une par compétition suivie toutes les 2 min pendant un match, rien hors des matchs).

- Voir ce que fait le service : `docker compose logs --tail 30 direct`
- Un passage à la main : `docker compose exec direct python direct.py --once`
- Vérifier que ESPN reconnaît toujours les 34 clubs de `config.json` : `docker compose exec direct python direct.py --check`
- Si un match n'apparaît pas en direct, c'est en général un nom d'équipe non reconnu : le `--check` le dit.
- Calendrier des coupes à la main : `docker compose exec direct python direct.py --cups` (écrit `coupes.json`, que la mise à jour suivante fusionne dans `data.json`). Les clubs y sont reconnus par leur identifiant ESPN, pas par leur nom (« US Marseille » n'est pas l'OM, « Lillestrom » n'est pas Lille).
- Agenda : `https://foot.sabaibo.com/ics/club-psg.ics` (un flux par club, avec son identifiant de `config.json`) ; la page propose le lien d'abonnement quand 1 à 3 clubs sont sélectionnés.
- La page ignore `live.json` s'il a plus de 15 minutes : si le service s'arrête, aucun match ne reste « en cours » à tort.

## Mettre à jour plus tard

- Une modification du code, de `config.json` ou de `extras.json` : `git push`, puis sur le VPS `~/foot-tv/deploy/deployer.sh`.
- **Retour arrière avant l'étape 8** : remettre le CNAME vers `bo-abe.github.io` chez OVH.

## Dépannage

| Symptôme | Piste |
|---|---|
| Pas de score ni de compositions pendant un match | `docker compose ps` (`direct` doit être `Up`), puis `docker compose logs --tail 30 direct` |
| `data.json` ne change pas | `journalctl -u foot-tv-maj.service -n 30 --no-pager` ; une erreur 403/429 de l'API signale une clé fausse ou une limite atteinte (10 appels/minute) |
| `FOOTBALL_DATA_TOKEN manquant` | `.env` absent ou vide dans `~/foot-tv` |
| Erreur de certificat juste après l'étape 6 | le DNS ne pointe pas encore vers le VPS ; attendez et regardez `docker logs bomb-arena-caddy-1 --tail 30` |
| `network edge declared as external, but could not be found` | `docker network create edge` (déjà fait normalement) |
