# Foot TV (gratuit, sans base de données)

> **Hébergement actuel : le VPS OVHcloud, en Docker** (voir `deploy/README.md`). Les étapes ci-dessous décrivent l'ancien hébergement sur GitHub Pages, gardé comme solution de secours.

1. Créez un compte gratuit sur https://www.football-data.org et copiez votre clé API.
2. Sur GitHub, créez un dépôt public et déposez-y tout le contenu de ce dossier, y compris `.github` (dossier caché).
3. Settings > Secrets and variables > Actions > New repository secret : `FOOTBALL_DATA_TOKEN` = votre clé.
4. Settings > Pages > Deploy from a branch > `main`, dossier `/docs`.
5. Actions > Mise à jour des matchs > Run workflow. Vérifiez le journal.
6. Partagez l'adresse https://VOTRE-NOM.github.io/NOM-DU-DEPOT/ (menu du navigateur > Ajouter à l'écran d'accueil).

## À savoir
- Coupes nationales et finale intercontinentale : à ajouter à la main dans `extras.json`. La Ligue Europa (Lyon) n'est pas incluse.
- Chaînes habituelles et adresses des programmes TV : `config.json`. L'adresse britannique est à vérifier au premier lancement.
- Les programmes TV ne couvrent que quelques jours ; au-delà, la chaîne affichée est la chaîne habituelle.
- Usage privé : vérifiez les conditions de football-data.org et de la source des programmes TV.
- Contrôle des clubs : FOOTBALL_DATA_TOKEN=... python update.py --check liste les clubs de config.json non reconnus par l'API ou reconnus en double.
- Le service worker (docs/sw.js) met la page et les dernières données en cache pour l'usage hors connexion.
