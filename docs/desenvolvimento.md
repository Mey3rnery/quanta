# Quanta para quem programa

[English](development.md) · [Como contribuir](../CONTRIBUTING.md)

Caderno de laboratório eletrônico (ELN) **e** gestor de laboratório para grupos de
**física experimental e computacional**. Veja também a [apresentação](../README.pt-BR.md).

## O que já funciona

- **Usuários e papéis**: administrador, técnico/gestor, membro, convidado; log de auditoria
- **Caderno**: projetos, entradas em Markdown + LaTeX com pré-visualização ao vivo,
  tags, busca full-text (ignora acentos), anexos
- **Integridade**: cada edição vira uma nova revisão; as revisões formam uma cadeia SHA-256,
  então qualquer alteração direta no banco é detectada ("Verificar cadeia")
- **Laboratórios**: vários labs no mesmo servidor, cada um com chefe, técnicos e membros
- **Equipamentos**: cadastro, situação (disponível / manutenção / fora de serviço), pessoas
  habilitadas, regras de reserva (aprovação, duração máxima, antecedência)
- **Agendamento**: calendário semanal, pedidos de qualquer laboratório, **técnico aprova e o chefe
  é avisado**, sem sobreposição de horários, check-in/check-out com **tempo de máquina** por pessoa
- **Rede entre laboratórios (federação)**: servidores Quanta diferentes se conectam com um código
  de convite; cada um vê e reserva os equipamentos que o outro compartilhar, com aprovação do
  técnico do dono e avisos voltando automaticamente (mesmo se o parceiro estiver fora do ar)
- **Manutenção**: planos preventivos e de calibração (por dias e/ou horas de uso, com checklist
  e lembretes), chamados corretivos que qualquer pessoa abre ("Reportar problema"), com
  equipamento fora de serviço e tempo parado; histórico com custos
- **Manutenção preditiva**: sensores por equipamento (vácuo, temperatura, nível de hélio…) com
  limites de atenção/alarme, gráfico, alerta automático e **previsão de quando o limite será
  atingido** pela tendência das leituras
- **Mensagens**: conversas diretas e grupos em tempo real, com Markdown + LaTeX, imagens (colar
  print com Ctrl+V, arrastar e soltar), PDFs e qualquer arquivo; **código colorido** (Python, C/C++,
  Fortran, Julia, MATLAB, LaTeX, inputs do QE/VASP…) com **comentários por linha**, copiar e
  baixar; **mensagens de voz**; **enquetes** (escolha única/múltipla, anônimas, com prazo);
  **eventos** com Vou/Talvez/Não vou e "Adicionar à agenda" (Google, Outlook, .ics) — quem
  confirma vê o evento no seu link de agenda; respostas, edição, silenciar; cópia por e-mail
  opcional (nunca / quando offline / sempre)
- **Conversas personalizáveis**: balões ou lista, cor das minhas mensagens, fundos (papel
  milimetrado, caderno pautado, quadro-negro, céu estrelado…) ou foto própria, tamanho do texto —
  para todas as conversas ou só uma
- **Ferramentas**: assistente de input DFT — cole um CIF/POSCAR/XYZ e receba o `pw.x` do Quantum
  ESPRESSO ou POSCAR/INCAR/KPOINTS do VASP (spin, +U, SOC, malha k pela densidade); identifica a rede de
  Bravais e gera o caminho de bandas (Γ–X–W–K…); as saídas de bandas e DOS viram gráficos com os rótulos e o gap
- **Exportação**: entrada ou projeto em PDF (LaTeX), .tex, Markdown, .zip com anexos e prova de
  integridade, e `.eln` (formato aberto entre cadernos eletrônicos)
- **Dados e medidas**: arraste arquivos de XRD (.xrdml, .ras, .xy), SQUID/PPMS (.dat), espectros
  (JCAMP-DX), CSV/Excel, saídas do QE e do VASP — gráfico automático, comparação de curvas, ajuste
  linear (Curie-Weiss, Arrhenius) e picos com Scherrer
- **Seminários e reuniões**: journal clubs, reuniões de grupo, colóquios e defesas com resumo em
  LaTeX, slides, presença, rodízio de apresentadores e lembretes — direto na agenda de cada um
- **Computação**: clusters, servidores e alocações externas; horas de CPU/GPU por pessoa e projeto,
  importadas do Slurm ou anotadas à mão, cotas com avisos e relatório mensal
- **Gases e criogenia**: cilindros, dewars e tanques com medidores de nível/pressão **anotados à mão,
  automáticos ou os dois**, previsão de quando acaba, lembrete de leitura, trocas e pedidos de N₂/He líquido
- **Inventário**: reagentes (CAS conferido, PubChem, GHS, FDS), materiais e terras raras, fontes
  radioativas (atividade atual pelo decaimento), licenças de software, consumíveis, amostras e peças;
  locais em árvore, histórico de uso, alertas de estoque mínimo e validade, etiquetas com QR,
  relatório de produtos controlados
- **Anotador de PDF** no chat: marca-texto, retângulo, caneta à mão livre e comentários com
  respostas, em tempo real para a conversa; **baixar anotado** gera anotações PDF de verdade
  (editáveis no Acrobat, Okular, Zotero…); o original nunca é alterado
- **Figurinhas**: importe do WhatsApp (.webp pelo WhatsApp Web, pasta do Android em .zip,
  pacotes .wastickers), GIFs, vídeos curtos e **figurinhas de áudio**; pacotes pessoais ou
  compartilhados com o servidor; salve figurinhas que recebeu
- **LaTeX** em todo lugar: `$…$`, `$$…$$`, `\(…\)`, `\[…\]`, atalhos do pacote `physics`
  (`\ket`, `\braket`, `\dv`, `\pdv`, `\abs`…), pré-visualização ao digitar, menu Σ de fórmulas
  e correção automática de `/int` → `\int`; "R$ 50" continua sendo dinheiro
- **E-mail integrado**: conecte sua conta (institucional, Gmail com senha de app, iCloud, Yahoo…)
  e leia/responda/encaminhe dentro do Quanta — pastas, busca, anexos, estrela, arquivar, lixeira,
  contador de não lidas; HTML limpo e isolado, **imagens externas bloqueadas** até você pedir;
  "Enviar para uma conversa" leva o e-mail e os anexos para o chat. Senhas guardadas
  criptografadas (chave em `secret.key` na pasta de dados — faça backup dela)
- **Notificações** no app (sino) e por e-mail (SMTP)
- **Agendas sincronizadas nos dois sentidos** (Google, Outlook/Microsoft 365, CalDAV: Nextcloud,
  iCloud…): reservas e eventos vão para a sua agenda; seus compromissos aparecem em **Minha
  agenda** e o Quanta avisa sobre conflito ao reservar — veja [docs/agendas.md](agendas.md)
- **Link de agenda (iCal)** pessoal para Google Agenda, Outlook e celular — sem configuração
- **Interface** em português e inglês, tema claro/escuro, funciona no celular

## Experimentar (demo com dois laboratórios)

```bash
cd frontend && npm install && npm run build && cd ..
uv run python scripts/demo.py
```

Sobe dois servidores já conectados e com dados de exemplo (pessoas, equipamentos, reservas,
planos de manutenção, um chamado e sensores com uma semana de leituras):
servidor A em http://localhost:8701 e servidor B em http://127.0.0.1:8702, senha `demo1234`
para todos. Os dados ficam em `demo-data/` e são recriados a cada execução (use `--keep` para
manter). Não mexe nos seus dados reais. Se o demo já estiver rodando, ele se recusa a começar
(use `--ports 8711,8712 --dir outra-pasta` para um segundo demo).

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

Gravar mensagens de voz exige HTTPS (ou `localhost`): os navegadores só liberam o microfone
em conexões seguras. O chat usa WebSocket em `/api/chat/ws`: no proxy, encaminhe também o *upgrade* de conexão
(no Nginx: `proxy_set_header Upgrade $http_upgrade; proxy_set_header Connection "upgrade";`).
Na nuvem, coloque atrás de um proxy HTTPS (Caddy, Nginx, Traefik) e use
`QUANTA_COOKIE_SECURE=true`. Recomenda-se criar o administrador pela linha de comando
antes de expor o servidor:

```bash
docker compose exec app quanta create-user ana --role admin --name "Ana"
```

## Conectar laboratórios em servidores diferentes

1. Admin do servidor A: **Administração → Rede de laboratórios → Gerar código**, e envia o código.
2. Admin do servidor B: mesma página → **Conectar com um código** → cola.
3. Técnicos/chefes marcam nos equipamentos **"Visível para laboratórios parceiros"**.

Daí em diante, em **Equipamentos → Laboratórios parceiros**, cada lado vê os equipamentos
compartilhados do outro, os horários ocupados (sem nomes) e pode pedir reserva. Os pedidos caem
na fila do técnico do dono do equipamento; a decisão volta e a pessoa é avisada no próprio servidor.

Segurança: o código de convite vale uma vez e expira em 7 dias; cada pedido entre servidores
é assinado (HMAC-SHA256) com uma chave combinada na conexão, com carimbo de tempo e proteção
contra reenvio; um parceiro pode ser suspenso a qualquer momento. Entre redes diferentes, use
HTTPS e configure `QUANTA_PUBLIC_URL` com o endereço público. Os relógios dos servidores
precisam estar certos (NTP), com até 5 minutos de diferença.

## Enviar leituras de sensores

Cadastre o sensor na aba **Manutenção** do equipamento; o Quanta mostra uma chave (uma vez só).
O instrumento, um Raspberry Pi ou um script envia leituras assim:

```bash
curl -X POST https://quanta.seu-lab.br/api/sensors/ingest \
  -H "Authorization: Bearer qs_..." -H "Content-Type: application/json" \
  -d '{"value": 2.3e-6}'
```

Também aceita lotes: `{"readings": [{"value": 1.2, "at": "2026-12-07T10:00:00-03:00"}, ...]}`.

## Configuração

| Variável | Padrão | |
|---|---|---|
| `QUANTA_DATA_DIR` | `~/.local/share/quanta` | anexos e arquivos de medida |
| `QUANTA_DATABASE_URL` | SQLite em `QUANTA_DATA_DIR` | ex.: `postgresql+psycopg://user:pw@host/quanta` |
| `QUANTA_COOKIE_SECURE` | `false` | `true` quando servido por HTTPS |
| `QUANTA_SESSION_DAYS` | `14` | duração do login |
| `QUANTA_PUBLIC_URL` | `http://127.0.0.1:8642` | endereço que as pessoas usam; vai nos e-mails e no link de agenda |
| `QUANTA_TIMEZONE` | `America/Sao_Paulo` | fuso dos horários nos e-mails |
| `QUANTA_SMTP_HOST` | (vazio = sem e-mail) | servidor de envio, ex.: `smtp.gmail.com`, `smtp.office365.com` |
| `QUANTA_SMTP_PORT` | `587` | |
| `QUANTA_SMTP_SECURITY` | `starttls` | `starttls`, `ssl` (porta 465) ou `none` |
| `QUANTA_SMTP_USER` / `QUANTA_SMTP_PASSWORD` | | no Gmail, use uma *senha de app* |
| `QUANTA_SMTP_FROM` | | remetente, ex.: `Quanta LMM <lmm@universidade.br>` |
| `QUANTA_MAX_UPLOAD_MB` | `200` | tamanho máximo de cada arquivo enviado no chat |
| `QUANTA_SECRET_KEY` | gerada em `secret.key` | chave (Fernet) que criptografa senhas de e-mail guardadas |
| `QUANTA_MAIL_ALLOW_PRIVATE_HOSTS` | `false` | permitir servidores de e-mail/CalDAV em rede interna (ex.: servidor do instituto) |
| `QUANTA_GOOGLE_CLIENT_ID` / `_SECRET` | (vazio) | Google Agenda — passo a passo em [docs/agendas.md](agendas.md) |
| `QUANTA_MICROSOFT_CLIENT_ID` / `_SECRET` / `_TENANT` | (vazio) / `common` | Outlook / Microsoft 365 |

## Estrutura

```
src/quanta/
  core/         usuários, login, papéis, auditoria
  notebook/     caderno: páginas, acesso, rascunhos, revisões, anexos, busca
  labs/         laboratórios e papéis (chefe, técnico, membro)
  equipment/    equipamentos, reservas, aprovação, tempo de máquina, feed iCal
  federation/   conexão entre servidores: convites, assinatura, fila de envio
  maintenance/  planos preventivos, calibrações, chamados, sensores e previsão
  chat/         conversas, mensagens, arquivos, código, voz, enquetes, eventos, tempo real
  mail/         caixa de e-mail pessoal via IMAP/SMTP
  calsync/      sincronização de agendas (CalDAV, Google, Microsoft)
  stickers/     pacotes de figurinhas
  migrations/   migrações do banco (Alembic)
frontend/       interface React + TypeScript + Mantine
tests/          testes da API (pytest)
```

## Testes

```bash
uv run pytest       # o teste de e-mail sobe um servidor GreenMail no Docker (pulado sem Docker)
cd frontend && npx tsc -b
```

Nova migração após mudar modelos:

```bash
QUANTA_DATABASE_URL=sqlite:///./dev.sqlite3 uv run alembic -c alembic.ini upgrade head
QUANTA_DATABASE_URL=sqlite:///./dev.sqlite3 uv run alembic -c alembic.ini revision --autogenerate -m "descrição"
```

## Licença

Quanta é software livre sob a [GNU Affero General Public License v3.0](../LICENSE) (AGPL-3.0).
Você pode usar, estudar, modificar e redistribuir. Se oferecer uma versão modificada para
outras pessoas pela rede (por exemplo, hospedando para outros laboratórios), precisa
disponibilizar o código-fonte dessas modificações sob a mesma licença.
