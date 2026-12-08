#!/bin/sh
# Geliştirme servislerini düz docker komutlarıyla başlatır (compose eklentisi olmayan kurulumlar için).
set -e
docker network inspect rota >/dev/null 2>&1 || docker network create rota
if docker inspect rota-postgres-1 >/dev/null 2>&1; then docker start rota-postgres-1; else
  docker run -d --name rota-postgres-1 --network rota --network-alias postgres -p 55432:5432 \
    -e POSTGRES_USER=rota -e POSTGRES_PASSWORD=rota-dev -e POSTGRES_DB=rota \
    -v rota_pgdata:/var/lib/postgresql/data postgres:17-alpine
fi
if docker inspect rota-gitea-1 >/dev/null 2>&1; then docker start rota-gitea-1; else
  docker run -d --name rota-gitea-1 --network rota --network-alias gitea -p 3300:3000 \
    -e GITEA__security__INSTALL_LOCK=true -e GITEA__server__ROOT_URL=http://gitea:3000/ \
    -e GITEA__service__DISABLE_REGISTRATION=true -e GITEA__database__DB_TYPE=sqlite3 \
    -e GITEA__repository__DEFAULT_BRANCH=main -v rota_giteadata:/data gitea/gitea:1.22
fi
