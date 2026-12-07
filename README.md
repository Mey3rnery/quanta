# Quanta

Caderno de laboratório eletrônico (ELN) local-first para **físicos experimentais e computacionais**.

## Status: MVP do núcleo

- **Projetos** classificados como experimental, computacional ou misto
- **Entradas** em Markdown com LaTeX (`$…$`, `$$…$$`), renderizado com KaTeX (funciona offline)
- **Histórico imutável**: editar uma entrada cria uma nova revisão; as revisões formam uma
  cadeia de hashes SHA-256, então qualquer alteração direta no banco é detectável (`/verify`)
- **Anexos** endereçados por conteúdo (SHA-256): deduplicados e verificáveis
- **Tags** e **busca full-text** (SQLite FTS5, ignora acentos)

## Roadmap

- [ ] Módulo experimental: medidas com metadados de equipamento/calibração, incertezas, gráficos
- [ ] Módulo computacional: registro de simulações (parâmetros, commit, ambiente, seed, hardware)
- [ ] Integração com Jupyter e git
- [ ] Exportação PDF/LaTeX
- [ ] Assinatura/carimbo de tempo de entradas

## Uso

```bash
uv sync
uv run quanta serve            # http://127.0.0.1:8642
```

Os dados ficam em `~/.local/share/quanta` (mude com `--data-dir` ou `QUANTA_DATA_DIR`).
O autor das revisões vem de `QUANTA_AUTHOR` (padrão: usuário do sistema).

## Desenvolvimento

```bash
uv run pytest
uv run quanta serve --reload --data-dir ./quanta-data
```
