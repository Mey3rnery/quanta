# CLAUDE.md — Quanta

Caderno de laboratório eletrônico (ELN) **e** gestor de laboratório (LIMS) para grupos de física
experimental e computacional. O `ROADMAP.md` tem a lista de módulos. Este arquivo guarda o que
**não** dá para ver no código: decisões do dono do projeto, convenções e armadilhas.

## Com quem você está trabalhando

- O dono do projeto **não é programador**. Ele trabalha com física computacional (tem Quantum
  ESPRESSO em `/opt/qe` e CUDA). Explique em **português simples**, sem jargão desnecessário, e diga
  como ele pode testar cada coisa nova (menu, botão, arquivo de exemplo).
- A visão dele é um app **"realmente completo"** e **muito intuitivo**. Interface simples vale mais
  do que opções escondidas.
- Os usuários são de vários tipos, e o projeto deve servir a todos:
  - **químicos**: reagentes, GHS, substâncias controladas;
  - **físicos experimentais**: fontes radioativas, terras raras, criogenia (LN₂/LHe), equipamentos;
  - **teóricos e computacionais**: horas de cluster, licenças de software, DFT, Monte Carlo.
- Ele testa em paralelo no próprio terminal (veja "Demo" abaixo).

## Limitações: anote sempre

Pedido dele (08/12/2026): toda limitação, simplificação ou coisa não testada com dado real vai para
`docs/limitacoes.md`, na hora em que aparecer, para revisitar depois. Ele prefere **seguir em frente** com o
roadmap e só voltar a uma limitação antes se ela atrapalhar o que vem a seguir. O Monte Carlo deve crescer para
atender cientistas de várias áreas (quântica, estado sólido, materiais, química), não só o Ising/Heisenberg básico.

## Comandos

```bash
uv run pytest -q                        # backend (~2 min; testes de e-mail usam GreenMail via docker)
cd frontend && npx tsc -b               # checagem de tipos (o `tsc --noEmit -p .` deixa passar erros que o build pega)
cd frontend && npm run build            # gera src/quanta/static/dist (fica fora do git)
uv run python scripts/demo.py           # demo: 2 servidores federados, portas 8701/8702, ./demo-data
uv run python scripts/demo.py --dir /tmp/x --ports 8711,8712   # sua cópia, sem tocar na dele
uv run python -m quanta.cli serve | create-user ...
```

- Sempre use `set -o pipefail` antes de `pytest | tail && git commit`. Já foi um commit para o ar
  com teste falhando.
- O banco é SQLite ou PostgreSQL. Para smoke test no Postgres use o `docker-compose.yml`.
  **Pendência:** reverificar os módulos novos no PostgreSQL.
- Para verificar a interface, use chromium headless via CDP: faça login pela API
  (`/api/auth/login`), injete o cookie e tire o screenshot. Senha da demo: `demo1234`.

## Demo: não atrapalhe a do usuário

- Antes de subir qualquer servidor ou demo, rode `ss -ltnp` e veja quem é o dono das portas
  8701/8702. Se for a demo dele, **não mate o processo e não apague o `demo-data/` dele**. Use
  `--dir` num diretório temporário e outras portas (a demo recusa portas ocupadas).
- Rodar `npm run build` troca o frontend que a demo dele já está servindo. Depois avise que ele
  precisa reiniciar a demo.

## Stack e convenções

- **Backend:** FastAPI, SQLAlchemy 2, Alembic, sessão por cookie httpOnly e senhas com Argon2.
  Papéis: admin, manager, member, guest. Um servidor hospeda vários laboratórios.
- **Frontend:** React 19, TypeScript, Vite, Mantine 9, TanStack Query e i18next.
- **Interface em pt-BR e en.** Toda string nova entra em `frontend/src/locales/pt-BR.ts` **e**
  `en.ts`. Não deixe texto fixo em português dentro dos `.tsx`.
- Mensagens de erro e avisos (`notes`) do backend saem em **português**.
- Commits são escritos em **português**: título curto e lista com "- ". Terminam com
  `Co-Authored-By: Claude …`.
- **Bibliotecas prontas são bem-vindas** (decisão dele, 08/12/2026, substitui a antiga regra "Python puro"). Para
  trabalho pesado (Monte Carlo, leitura de formatos complicados, álgebra numérica, editor de texto) use bibliotecas
  maduras em vez de escrever do zero, desde que:
  - a licença seja compatível com AGPL (MIT, BSD, Apache-2.0, MPL-2.0, LGPL, GPL; nada de "só uso não comercial");
  - tenham pacote pronto para Linux, Windows e macOS (o app desktop vai embutir tudo num instalador só).
  - Pedido dele (08/12/2026): **leitura de arquivos, Monte Carlo e visualização 3D** devem usar bibliotecas
    especializadas, mesmo que não sejam Python (via módulo de ponte: binding, programa externo ou JS/WASM no
    navegador). A parte de **DFT fica como está** (`tools/dft.py`, `tools/symmetry.py`, `data/electronic.py`):
    ele achou as bibliotecas existentes piores do que o que foi feito aqui.
  - Leitores: `data/bridge.py` liga cada formato à biblioteca (RosettaSciIO, astropy, fabio, gwyfile, galvani,
    brukeropus, h5py, Pillow) e vem **antes** dos leitores próprios em `readers.READERS`; se a biblioteca recusa,
    o leitor próprio tenta. Antes de adotar uma biblioteca, confira: licença, instalador para Linux/Windows/Mac no
    Python atual, se ainda é mantida (a nanonispy quebrava com numpy 2; o xylib-py não tem wheel) e se não puxa
    dependências pesadas (SpectroChemPy, pySPM).
- Entradas do caderno são **revisões só de acréscimo**, encadeadas por hash SHA-256. Nunca edite nem
  apague uma revisão.
- **Ligações (08/12/2026):** o `@` do editor insere o conteúdo inline `ref` (`kind`, `id`, `label`), que vira um link
  para a página no Markdown. O servidor lê as referências **do Markdown** de cada revisão nova (`notebook/refs.py`,
  tabela `entry_refs`) e mostra "Citado no caderno" com `components/links.tsx: Backlinks`. Os dados guardam
  `item_id`, `equipment_id`, `booking_id`, `entry_id` (cartão "Onde e em quê foi medido").
- **Backup (08/12/2026):** `core/backup.py` (zip com manifest + SHA-256; worker diário em `<data dir>/backups`;
  `QUANTA_BACKUP_HOURS`, `QUANTA_BACKUP_KEEP`); `quanta backup` / `quanta restore` no `cli.py`. Login: `core/twofactor.py`
  (limite de tentativas em memória + TOTP com pyotp); os testes zeram o contador (fixture autouse no conftest).
- **Assinaturas (08/12/2026):** `notebook/signing.py` (tabela `entry_signatures`; pedido de testemunha = linha
  `pending`). `sig_hash` cobre o hash da revisão + quem + papel + significado + hora; a verificação da cadeia confere.
  Carimbo de tempo RFC 3161 opcional (`QUANTA_TSA_URL`, `notebook/timestamp.py` com asn1crypto). O freetsa.org recusava
  pedidos em 08/12/2026; DigiCert e Sectigo funcionaram.
- **Inventário (08/12/2026):** `inventory/storage.py` (classes de armazenamento e pares incompatíveis),
  `inventory/importer.py` (planilha .xlsx/.csv; `api_utils.cas_valid` fica fora do `api.py` para evitar import
  circular), `inventory/orders.py` (pedidos, cotações, recebimento, `/inventory/costs`). O GHS do PubChem vem do
  PUG-View (`ghs_from_pubchem`); o teste usa o registro real da acetona em `tests/data/pubchem_ghs_acetone.json`.
  Preço por unidade em `Item.unit_price` (vem do pedido recebido ou da coluna "Preço" da planilha).
- **Editor do caderno:** BlockNote (`components/blocks/`). A revisão guarda o JSON dos blocos em `blocks` (entra no
  hash só quando não está vazio, para não mudar o hash das revisões antigas) e o Markdown gerado em `body`.
  Não importe `@blocknote/mantine/style.css`: ele recarrega o CSS do Mantine e estraga o tema do app (use
  `blocknoteStyles.css` + `blocks.css`).
- Os gráficos usam um único componente, `frontend/src/components/DataChart.tsx` (SVG próprio, sem
  biblioteca). Ele tem rótulos de eixo k, linhas de referência e cor por série.

### Alembic: revise sempre a migração gerada

O `autogenerate` erra de três jeitos:

- tenta apagar as tabelas FTS5, que já estão excluídas no `env.py`;
- cria colunas NOT NULL sem `server_default`;
- cria chaves estrangeiras sem nome, e o modo batch do SQLite precisa de nomes.

## Decisões do dono do projeto

- **Licença AGPL-3.0.** O repositório `github.com/Mey3rnery/quanta` é **público** desde 08/12/2026.
  O histórico foi reescrito com o autor noreply. O `git config` local do repositório já aponta para
  esse e-mail noreply: não troque. Push normal está liberado; push forçado só com pedido dele.
- **Implantação:** servidor do laboratório ou nuvem, via Docker. Além disso, o objetivo é virar um
  **app desktop de um clique** (sem Docker para o usuário final) em Linux, Windows e macOS, e depois
  Android/iOS.
  - Plano recomendado, ainda **não iniciado**: Tauri 2 com o backend Python embutido (SQLite);
    modo "este PC é o hub do laboratório", com descoberta na rede local e pareamento por código;
    sincronização local-first do caderno e do chat; o hub manda em reservas e inventário; celular
    como cliente (primeiro PWA).
  - Só comece quando ele pedir.
- **Reservas:** o técnico aprova e o chefe do laboratório é avisado (e pode cancelar).
- **Federação entre servidores:**
  - pareamento por código de convite e requisições assinadas com HMAC;
  - pessoas de outro servidor viram usuários-sombra;
  - envios ficam numa outbox com novas tentativas;
  - equipamento só é compartilhado se estiver marcado.
  - **Pendência:** federar seminários e inventário.
- **Medidores e sensores:** todo medidor precisa aceitar **leitura digitada à mão** e **entrada
  automática**, porque muitos laboratórios não têm automação.
  - Na leitura manual, o técnico define a grandeza, a unidade, o eixo e os limites, e pode colar
    os valores direto do caderno.
- **Agendas:**
  - o feed iCal é o caminho sem configuração;
  - a sincronização nos dois sentidos (CalDAV, Google, Microsoft) exige que cada instalação
    registre o próprio app OAuth (veja `docs/agendas.md`).
- **Ainda não feito:**
  - Google Drive e OneDrive;
  - e-mail via OAuth da Microsoft (hoje é IMAP/SMTP com senha criptografada por Fernet).

## DFT, bandas e pós-processamento

- `tools/structure.py` lê CIF (expande a simetria), POSCAR e XYZ. `tools/dft.py` gera as entradas
  do `pw.x` e do VASP. **Pseudopotenciais e POTCAR não são distribuídos** (licença): o app só dá a
  dica.
- `tools/symmetry.py` acha a rede de Bravais e o caminho k na convenção de **Setyawan-Curtarolo**,
  a mesma do Materials Project, AFLOW e pymatgen. Os rótulos devem continuar compatíveis com eles.
  - Foi validado contra o pymatgen em 70 estruturas.
  - A tolerância é 0,01 Å, mais rígida que a do pymatgen (que aceita 5° nos ângulos). Por isso
    células com β ≈ 93° ficam monoclínicas aqui e viram ortorrômbicas lá. Isso é intencional.
  - Para validar de novo, instale pymatgen num **venv temporário**, nunca como dependência do
    projeto.
- Por padrão a entrada é gerada na **célula primitiva padrão**. Avise que o scf e as bandas precisam
  usar a mesma célula.
- Ordem antiferromagnética ainda não funciona por rótulo de sítio: o parser guarda só o elemento.
- **Armadilha do QE:** com 100 ou mais pontos k, o `pw.x` só imprime os autovalores com
  `verbosity='high'`. O gerador já coloca isso em bands/nscf.
- `data/electronic.py` lê:
  - QE: saída do `pw.x` bands/nscf e do `dos.x`/`projwfc.x`;
  - VASP: `vasprun.xml` e `DOSCAR`.
  - Os rótulos de alta simetria saem casando os pontos k com o caminho da estrutura do próprio
    arquivo.
  - Os testes usam saídas **reais** do QE 7.2 (Si PBE, gap indireto de 0,57 eV) em `tests/data/`.
- **Máquina do usuário:** o `/opt/qe/qe-7.2/bin/pw.x` está quebrado. O Intel MKL foi atualizado
  para 2026.2 (`.so.3`) e os links `.so.2` ficaram órfãos.
  - Para rodar testes, crie um diretório temporário com `libmkl_{gf_lp64,sequential,core}.so.2`
    apontando para `/opt/intel/oneapi/mkl/2026.2/lib/*.so.3` e coloque-o no `LD_LIBRARY_PATH`.
  - O conserto definitivo precisa do sudo dele.

### O tipo de recurso que ele gosta (pedido em 08/12/2026)

"Jogar a saída do programa e receber o gráfico ou o número pronto", como a estrutura de bandas a
partir da saída do QE. Ele pediu que ideias assim entrem no roadmap. A lista está na seção 9 do
`ROADMAP.md`:

- PDOS e fat bands;
- bandas e DOS lado a lado;
- massa efetiva;
- comparar bandas;
- convergência de ecut e pontos k;
- passos da relaxação;
- equação de estado (Birch-Murnaghan);
- fônons;
- momentos por sítio;
- propriedades ópticas;
- visualizador 3D e zona de Brillouin;
- superfície de Fermi.

Feitos em 08/12/2026: PDOS do `projwfc.x` (`electronic.merge_pdos`, agrupado no upload de `data/api.py`),
bandas + DOS lado a lado (`SideProfile` em `DataChart.tsx`) e equação de estado (`tools/eos.py`, aba em
`/tools/eos`, conferida contra o `ev.x`). Comparar bandas também (`BandsCompare` em `Data.tsx`, quando todos os conjuntos são bandas). Depois: massa
efetiva (`electronic.effective_masses`), convergência (`tools/convergence.py`, aba `/tools/convergence`) e relaxação
(`electronic.read_qe_relax`, tipo `relax`, estrutura final em `meta.final_structure`).

Seção 9 concluída em 08/12/2026:
- fat bands (`electronic.attach_projections`, juntadas no upload por `_is_bands` + `is_projection`);
- fônons (`read_matdyn_freq`/`read_phonopy_band`; a estrutura vem do scf/ph.x do mesmo envio, `_batch_structure`);
- momentos por sítio (`meta.site_moments`, leitor de OUTCAR) e ópticas (`merge_epsilon`, `optics_parsed`);
- visualizador 3D e zona de Brillouin (`tools/view.py`, `components/Viewer3D.tsx`: 3Dmol.js e Three.js, carregados
  só quando o 3D abre);
- densidade de carga/potencial (`data/density.py`, tipo `density`; `/api/data/{id}/volume` devolve um .cube
  normalizado e reduzido, que o 3Dmol desenha);
- superfície de Fermi (`data/fermi.py`, endpoint `/api/data/{id}/fermi-surface`, calculada do original sob demanda);
- série de convergência + Slurm (`tools/api.py: _series, _slurm`, `/api/tools/generate/zip`);
- Monte Carlo no navegador (`pages/tools/mc.worker.ts`, Web Worker: 6 redes, Ising/XY/Heisenberg, Metropolis/Wolff).
- Monte Carlo com programas (`tools/montecarlo.py`, `pages/tools/McExternal.tsx`): RASPA3 roda dentro do servidor
  pelo `raspalib` (PyPI, MIT, wheels para os 3 sistemas); VAMPIRE só gera entrada e lê `output`, e roda aqui se
  `vampire-serial` estiver no PATH. Cálculos em segundo plano: `tools/jobs.py` (em memória, máx. 2); o resultado
  entra por `data.api.ingest`, o mesmo caminho do upload. Saídas reais nos testes: `tests/data/vampire_co`,
  `raspa_mfi_methane.zip` (metano em silicalita).
- `_labels` casa pontos k também pela estrela de simetria (caminhos escritos à mão), mas prefere o próprio ponto
  da convenção (K e U são equivalentes no fcc e o caminho os chama de nomes diferentes).
- O phonopy não foi instalado (bloqueado pela permissão automática): o teste do `band.yaml` é sintético.

- **Pedido dele (08/12/2026):** o usuário só joga os arquivos como os programas geram, e o gráfico já sai pronto.
  Nada de editar arquivo, renomear ou digitar valor que esteja em outra saída. Escalas automáticas, nada cortado.
  - O E_F vem da saída do **scf** enviada no mesmo envio (`_batch_fermi`), nunca de bands/nscf.
- Avisos dos leitores (`Parsed.notes`) ficam em `meta.read_notes` e aparecem num alerta na página do dado.
- A PDOS real do QE tem pequenos valores negativos (alargamento Marzari-Vanderbilt): não é erro.
- Saídas reais para testes: `tests/data/pdos_si`, `pdos_fe` (spin, bandas de metal), `eos_si` (7 volumes),
  `conv_si` (ecut e malha k), `relax_si` (relax e vc-relax), `si_fine.bands.out` (200 pontos, massa efetiva) + `si_fine.projwfc.out`,
  `phonon_si` (ph.x 3×3×3, matdyn), `optics_si` (epsilon.x), `fe_afm.scf.out` (AFM), `pb_fs.bxsf` (fs.x),
  `si.rho.cube` (pp.x).

## Pendências gerais (fora as do ROADMAP)

- Leitores de dados: Bruker .brml, HDF5/NeXus e mais microscopia (veja `docs/limitacoes.md`).
