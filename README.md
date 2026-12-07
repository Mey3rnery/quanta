# Quanta

Caderno de laboratório eletrônico (ELN) **e** gestor de laboratório para grupos de
**física experimental e computacional**. Veja a visão completa em [ROADMAP.md](ROADMAP.md).

## O que já funciona

- **Usuários e papéis**: administrador, técnico/gestor, membro, convidado; log de auditoria
- **Caderno**: projetos, entradas em Markdown + LaTeX com pré-visualização ao vivo,
  tags, busca full-text (ignora acentos), anexos
- **Integridade**: cada edição vira uma nova revisão; as revisões formam uma cadeia SHA-256,
  então qualquer alteração direta no banco é detectada ("Verificar cadeia")
- **Interface** em português e inglês, tema claro/escuro, funciona no celular

## Rodar no seu computador (desenvolvimento)

Requisitos: Python ≥ 3.11 com [uv](https://docs.astral.sh/uv/), Node ≥ 20.

```bash
uv sync
cd frontend && npm install && npm run build && cd ..
uv run quanta serve                 # http://127.0.0.1:8642
```

Na primeira vez a interface pede para criar a conta de administrador.
Dados ficam em `~/.local/share/quanta` (mude com `--data-dir` ou `QUANTA_DATA_DIR`).

Desenvolvimento da interface com recarga automática:

```bash
uv run quanta serve --reload        # terminal 1: API em :8642
cd frontend && npm run dev          # terminal 2: UI em http://localhost:5173
```

## Servidor do laboratório ou nuvem (Docker + PostgreSQL)

```bash
cp .env.example .env                # defina POSTGRES_PASSWORD
docker compose up -d                # http://<servidor>:8642
```

Na nuvem, coloque atrás de um proxy HTTPS (Caddy, Nginx, Traefik) e use
`QUANTA_COOKIE_SECURE=true`. Recomenda-se criar o administrador pela linha de comando
antes de expor o servidor:

```bash
docker compose exec app quanta create-user pedro --role admin --name "Pedro"
```

## Configuração

| Variável | Padrão | |
|---|---|---|
| `QUANTA_DATA_DIR` | `~/.local/share/quanta` | anexos e arquivos de medida |
| `QUANTA_DATABASE_URL` | SQLite em `QUANTA_DATA_DIR` | ex.: `postgresql+psycopg://user:pw@host/quanta` |
| `QUANTA_COOKIE_SECURE` | `false` | `true` quando servido por HTTPS |
| `QUANTA_SESSION_DAYS` | `14` | duração do login |

## Estrutura

```
src/quanta/
  core/         usuários, login, papéis, auditoria
  notebook/     caderno: projetos, entradas, revisões, anexos, busca
  migrations/   migrações do banco (Alembic)
frontend/       interface React + TypeScript + Mantine
tests/          testes da API (pytest)
```

## Testes

```bash
uv run pytest
cd frontend && npx tsc -b
```

Nova migração após mudar modelos:

```bash
QUANTA_DATABASE_URL=sqlite:///./dev.sqlite3 uv run alembic -c alembic.ini upgrade head
QUANTA_DATABASE_URL=sqlite:///./dev.sqlite3 uv run alembic -c alembic.ini revision --autogenerate -m "descrição"
```
