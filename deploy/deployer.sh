#!/usr/bin/env bash
#
# Deploiement de Foot TV sur le VPS, depuis le depot clone dans ~/foot-tv.
#
#   ~/foot-tv/deploy/deployer.sh     # mettre `main` en ligne
#
# L'ancienne image continue de servir pendant le build ; le site n'est coupe
# que les quelques secondes du remplacement du conteneur. Un build rate ne
# remplace rien. Le volume `donnees` (data.json) n'est jamais touche.

set -euo pipefail

# Tout le script tient dans une fonction, appelee a la derniere ligne : le
# `git pull` peut reecrire ce fichier pendant qu'il tourne, et bash lit ses
# scripts au fil de l'execution.
main() {
  cd "$(dirname "$0")/.."

  echo "==> Recuperation de main"
  git pull --ff-only --quiet
  local commit
  commit=$(git rev-parse --short HEAD)

  echo "==> Build ($commit)"
  docker compose build

  echo "==> Mise en ligne"
  docker compose up -d --no-build --wait web direct

  # Pour qu'un changement de config.json ou d'extras.json (rebuild de `maj`)
  # soit visible tout de suite, sans attendre le prochain creneau du timer.
  # Un echec n'est pas grave : l'ancien data.json reste servi.
  echo "==> Mise a jour des matchs"
  docker compose run --rm -T maj || echo "Mise a jour echouee : les donnees precedentes restent en ligne."

  echo "OK : $commit en ligne"

  # Images orphelines de Foot TV, et d'elles seules.
  docker image prune -f --filter label=projet=foot-tv > /dev/null
}

main "$@"
exit
