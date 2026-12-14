# Agendas sincronizadas (Google, Outlook, CalDAV)

O Quanta sincroniza **nos dois sentidos** com a agenda de cada pessoa:

- **Quanta → sua agenda**: suas reservas de equipamento e os eventos do chat em que você
  respondeu *Vou* ou *Talvez* são criados, atualizados e removidos automaticamente.
- **Sua agenda → Quanta**: seus compromissos aparecem em **Minha agenda** e o Quanta avisa
  quando você tenta reservar um equipamento num horário ocupado.

A sincronização roda a cada 10 minutos e também pelo botão **Sincronizar agora**.
O Quanta nunca altera eventos que não foram criados por ele.

## CalDAV (Nextcloud, iCloud, Fastmail, Zimbra, servidores de universidade)

Não precisa configurar nada no servidor. Cada pessoa vai em **Minha agenda → Outra agenda
(CalDAV)** e informa endereço, usuário e uma **senha de app**:

| Serviço | Endereço CalDAV |
|---|---|
| Nextcloud | `https://SEU-SERVIDOR/remote.php/dav/` |
| iCloud | `https://caldav.icloud.com/` (senha de app em appleid.apple.com) |
| Fastmail | `https://caldav.fastmail.com/dav/` |
| Zimbra | `https://SEU-SERVIDOR/dav/` |

Por segurança só endereços `https://` são aceitos. Para um servidor CalDAV na rede interna
do instituto, o administrador pode liberar com `QUANTA_MAIL_ALLOW_PRIVATE_HOSTS=true`.

## Google Agenda (OAuth) — passo a passo para o administrador

Feito **uma vez por instalação** do Quanta; depois cada pessoa só clica em "Google Agenda".

1. Acesse <https://console.cloud.google.com/> com uma conta Google (pode ser a do laboratório)
   e crie um projeto: menu do topo → **Novo projeto** → nome "Quanta LMM" → **Criar**.
2. **APIs e serviços → Biblioteca** → procure **Google Calendar API** → **Ativar**.
3. **APIs e serviços → Tela de consentimento OAuth** (ou "Google Auth Platform → Branding"):
   - Tipo de usuário: **Externo** (ou **Interno** se a universidade usa Google Workspace e
     todos têm e-mail da instituição).
   - Nome do app: "Quanta", e-mail de suporte, e-mail de contato do desenvolvedor.
   - **Escopos**: adicione `.../auth/calendar.events` e `.../auth/calendar.readonly`.
   - **Usuários de teste**: enquanto o app estiver em modo de teste, adicione aqui o e-mail
     Google de cada pessoa do laboratório (até 100). Para não ter esse limite, publique o app
     (o Google pode pedir verificação por causa do escopo de agenda).
4. **APIs e serviços → Credenciais → Criar credenciais → ID do cliente OAuth**:
   - Tipo: **Aplicativo da Web**.
   - **URIs de redirecionamento autorizados**:
     `https://ENDEREÇO-DO-QUANTA/api/calsync/oauth/google/callback`
     (o mesmo endereço de `QUANTA_PUBLIC_URL`; para testes locais vale
     `http://localhost:8642/api/calsync/oauth/google/callback`).
   - **Criar** → copie o **ID do cliente** e a **Chave secreta do cliente**.
5. No servidor do Quanta (arquivo `.env` do Docker ou variáveis de ambiente):
   ```
   QUANTA_GOOGLE_CLIENT_ID=123456789-abc.apps.googleusercontent.com
   QUANTA_GOOGLE_CLIENT_SECRET=GOCSPX-...
   ```
   e reinicie o Quanta. O botão **Google Agenda** fica ativo em *Minha agenda*.

## Outlook / Microsoft 365 (OAuth) — passo a passo para o administrador

1. Acesse <https://entra.microsoft.com/> (ou portal.azure.com → *Microsoft Entra ID*).
   Em universidades, normalmente quem pode registrar apps é a TI — mostre este passo a passo.
2. **Aplicativos → Registros de aplicativo → Novo registro**:
   - Nome: "Quanta".
   - Tipos de conta: **Contas em qualquer diretório organizacional e contas pessoais**
     (ou só da sua organização, se for o caso).
   - URI de redirecionamento: plataforma **Web**,
     `https://ENDEREÇO-DO-QUANTA/api/calsync/oauth/microsoft/callback`.
3. Na página do app: **Permissões de API → Adicionar → Microsoft Graph → Permissões delegadas**:
   `Calendars.ReadWrite`, `User.Read`, `offline_access` (e conceda consentimento de
   administrador se a organização exigir).
4. **Certificados e segredos → Novo segredo do cliente** → copie o **Valor** (aparece uma vez).
5. Copie o **ID do aplicativo (cliente)** da visão geral e configure:
   ```
   QUANTA_MICROSOFT_CLIENT_ID=...
   QUANTA_MICROSOFT_CLIENT_SECRET=...
   QUANTA_MICROSOFT_TENANT=common        # ou o ID do diretório para restringir à instituição
   ```
   e reinicie. O botão **Outlook / Microsoft 365** fica ativo.

## Segurança

- Senhas e tokens ficam criptografados no servidor (chave `secret.key` / `QUANTA_SECRET_KEY`).
- O link de autorização carrega um `state` cifrado com quem pediu e quando (vale 10 min).
- Desconectar uma agenda remove dela o que o Quanta tinha criado.
- Sem conectar conta nenhuma, o link iCal pessoal (em *Minha agenda*) continua disponível
  como alternativa somente de leitura.
