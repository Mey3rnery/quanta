# Instalar o Quanta

[English](install.md) · [Voltar](../README.pt-BR.md)

Baixe em **[Releases](../../../releases/latest)**. Os números no nome do arquivo mudam a cada versão.

## Windows

Windows 10 ou 11, 64 bits. Não precisa ser administrador.

1. Baixe o `Quanta-…-setup.exe` e abra.
2. O Windows pode mostrar *"O Windows protegeu o computador"*, porque o instalador não tem assinatura paga. Clique em **Mais informações** → **Executar assim mesmo**.
3. Abra o **Quanta** pelo menu Iniciar.

Para atualizar, instale a versão nova por cima: os dados continuam lá. Para remover: **Configurações → Aplicativos → Quanta**.

## Linux

64 bits (x86_64), da idade do Ubuntu 22.04 ou mais novo.

**AppImage** (qualquer distribuição):

```bash
chmod +x Quanta-*-x86_64.AppImage
./Quanta-*-x86_64.AppImage
```

Ele usa o WebKitGTK 4.1 do sistema. Se faltar, o Quanta mostra o comando para instalar:

| | |
|---|---|
| Ubuntu / Debian | `sudo apt install libwebkit2gtk-4.1-0 gstreamer1.0-plugins-good ocl-icd-libopencl1` |
| Fedora | `sudo dnf install webkit2gtk4.1 gstreamer1-plugins-good ocl-icd` |
| Arch | `sudo pacman -S webkit2gtk-4.1 gst-plugins-good ocl-icd` |

No **Ubuntu / Debian** e no **Fedora** também há pacotes, que já trazem o que precisa:

```bash
sudo apt install ./Quanta*.deb      # Ubuntu, Debian
sudo dnf install ./Quanta*.rpm      # Fedora
```

## Android

Android 10 ou mais novo, celular ou tablet. O app se conecta a um computador do laboratório que tenha o Quanta; sozinho ele não funciona.

1. Abra o `Quanta-….apk` no celular.
2. O Android pede para permitir a instalação de apps dessa fonte. Permita e volte.
3. Abra o Quanta e leia o QR code que aparece no computador do laboratório, ou digite o código (veja abaixo).

## Primeiro uso

A primeira tela pergunta como você vai usar o Quanta neste computador:

- **Começar neste computador**: um caderno só seu, ou o primeiro computador de um laboratório novo. Crie sua conta e pronto.
- **Entrar num laboratório que já usa o Quanta**: digite o código que aparece no computador do laboratório.

### Conectar outros computadores e celulares

1. No computador que guarda tudo (o **hub**), abra **Administração → Aparelhos** e ligue a conexão.
2. Clique em **Conectar um aparelho**. No celular, leia o QR code; no computador, digite o código.
3. Deixe o hub ligado. Os outros o encontram no mesmo Wi-Fi.

Para usar de fora do laboratório, ligue essa opção na mesma tela. Se um aparelho não consegue entrar, quase sempre é o firewall do hub: a tela mostra como liberar.

## Onde ficam os dados

| | |
|---|---|
| Windows | `%APPDATA%\io.github.mey3rnery.quanta` |
| Linux (app) | `~/.local/share/io.github.mey3rnery.quanta` |
| Linha de comando | `~/.local/share/quanta` |
| Docker | os volumes `pgdata` e `files` |

O Quanta faz uma cópia de segurança por dia na pasta `backups`, ali dentro. Copie para outro disco: uma cópia no mesmo computador se perde junto com ele.

## Servidor com Docker

Opcional, para um servidor do laboratório ou da universidade que as pessoas abrem no navegador.

```bash
git clone https://github.com/Mey3rnery/quanta.git && cd quanta
cp .env.example .env                 # escolha a POSTGRES_PASSWORD
docker compose up -d
docker compose exec app quanta create-user ana --role admin --name "Ana"
```

Abra `http://<servidor>:8642`. Na internet, coloque atrás de um proxy com HTTPS (Caddy, Nginx, Traefik) e defina `QUANTA_COOKIE_SECURE=true` e `QUANTA_PUBLIC_URL` no `.env`. Microfone, câmera e caneta só funcionam por completo com HTTPS.

## Comandos

Para rodar a partir do código é preciso ter o [uv](https://docs.astral.sh/uv/) e o Node 22:

```bash
git clone https://github.com/Mey3rnery/quanta.git && cd quanta
uv sync
cd frontend && npm install && npm run build && cd ..
```

| Comando | |
|---|---|
| `uv run quanta serve` | liga o Quanta em http://127.0.0.1:8642 |
| `uv run quanta serve --host 0.0.0.0 --https-port 8743` | também para outros aparelhos da rede, com HTTPS |
| `uv run quanta create-user ana --role admin` | cria uma pessoa (`admin`, `manager`, `member` ou `guest`); pede a senha |
| `uv run quanta backup` | faz uma cópia de segurança agora |
| `uv run quanta restore arquivo.zip` | traz uma cópia de volta (desligue o Quanta antes) |
| `uv run quanta --data-dir PASTA serve` | guarda os dados em outra pasta |
| `uv run python scripts/demo.py` | demonstração com dois laboratórios, senha `demo1234` (não mexe nos seus dados) |
| `uv run pytest` | os testes |

No Docker, escreva `docker compose exec app` antes de `quanta`.
