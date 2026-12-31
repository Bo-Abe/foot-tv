# syntax=docker/dockerfile:1
#
# Deux images, un seul depot :
#   site : nginx qui sert docs/ ; data.json vient du volume /donnees
#   maj  : python qui lance update.py et ecrit data.json dans ce volume
#
# Les deux tournent sans privileges (uid 101) et se partagent /donnees.

FROM nginxinc/nginx-unprivileged:stable-alpine AS site
LABEL projet=foot-tv
USER root
RUN mkdir /donnees /seed && chown 101:101 /donnees
COPY docs/ /usr/share/nginx/html/
# Le data.json de l'image ne sert que d'amorce : le site lit celui du volume.
RUN mv /usr/share/nginx/html/data.json /seed/data.json && chmod 644 /seed/data.json
COPY deploy/nginx.conf /etc/nginx/conf.d/default.conf
COPY --chmod=755 deploy/donnees-initiales.sh /docker-entrypoint.d/40-donnees-initiales.sh
USER 101

FROM python:3.12-slim AS maj
LABEL projet=foot-tv
RUN mkdir /donnees && chown 101:101 /donnees
WORKDIR /app
COPY update.py direct.py ics.py config.json extras.json ./
ENV DATA_FILE=/donnees/data.json PYTHONUNBUFFERED=1
USER 101
CMD ["python", "update.py"]
