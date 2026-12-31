# Foot TV (gratuit, sans base de données)

> **Hébergement actuel : le VPS OVHcloud, en Docker** (voir `deploy/README.md`). Les étapes ci-dessous décrivent l'ancien hébergement sur GitHub Pages, gardé comme solution de secours. Pendant les matchs, la page affiche score, minute, buteurs et compositions (`direct.py`, source ESPN non officielle) ; sous les matchs du jour, une section « Hier » rappelle les scores de la veille.

1. Créez un compte gratuit sur https://www.football-data.org et copiez votre clé API.
2. Sur GitHub, créez un dépôt public et déposez-y tout le contenu de ce dossier, y compris `.github` (dossier caché).
3. Settings > Secrets and variables > Actions > New repository secret : `FOOTBALL_DATA_TOKEN` = votre clé.
4. Settings > Pages > Deploy from a branch > `main`, dossier `/docs`.
5. Actions > Mise à jour des matchs > Run workflow. Vérifiez le journal.
6. Partagez l'adresse https://VOTRE-NOM.github.io/NOM-DU-DEPOT/ (menu du navigateur > Ajouter à l'écran d'accueil).

## À savoir
- Clubs : les 5 championnats sont affichés en entier (tous les clubs, tous les matchs). Les 34 clubs de `config.json` restent « vos clubs » : ce sont les seuls dont `direct.py` suit les compositions et remplacements, et les seuls des coupes. La Ligue des champions est affichée en entier (groupe « Europe » pour les clubs hors des 5 championnats). Les autres clubs ont une clé `t<identifiant>` (générée), un score et des buteurs en direct, et leur classement. Pour ajouter un club « suivi », ajoutez-le à `teams` et `names` de `config.json` (et à `GROUPS` dans la page pour l'ordre).
- Onglet « Classements » : tableaux complets des 5 championnats et de la Ligue des champions (rang, J, V, N, D, buts, différence, points), tirés de `/standings` de football-data.org ; un clic sur un club affiche ses matchs.
- Coupes nationales et Ligue Europa : le calendrier vient d'ESPN (`direct.py`, fichier `coupes.json`, toutes les 6 h), seulement pour vos clubs. La finale intercontinentale et les chaînes de diffusion des coupes se saisissent à la main dans `extras.json` ; une entrée de `extras.json` l'emporte sur le même match venu d'ESPN.
- Agenda : chaque match a un fichier `ics/<id>.ics` (rappel 15 min avant) et chaque club un flux `ics/club-<id>.ics` auquel on s'abonne depuis la page (Apple, Google Agenda, Outlook). Générés par `update.py` dans le volume du VPS.
- Chaînes habituelles et adresses des programmes TV : `config.json`. L'adresse britannique est à vérifier au premier lancement.
- Les programmes TV ne couvrent que quelques jours ; au-delà, la chaîne affichée est la chaîne habituelle.
- Usage privé : vérifiez les conditions de football-data.org et de la source des programmes TV.
- Contrôle des clubs : FOOTBALL_DATA_TOKEN=... python update.py --check liste les clubs de config.json non reconnus par l'API ou reconnus en double.
- Le service worker (docs/sw.js) met la page et les dernières données en cache pour l'usage hors connexion.
