#!/bin/sh
# Execute par l'entrypoint de l'image nginx a chaque demarrage : sur un volume
# vide, copie le data.json de l'image pour que le site ait des donnees avant
# la premiere mise a jour. Ne touche jamais a un fichier deja present.
set -eu
if [ ! -f /donnees/data.json ]; then
  cp /seed/data.json /donnees/data.json
  echo "donnees-initiales : data.json copie depuis l'image"
fi
