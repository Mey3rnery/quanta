# Installing Quanta

[Português](instalar.md) · [Back](../README.md)

Download from **[Releases](../../../releases/latest)**. The numbers in the file names change with each version.

## Windows

Windows 10 or 11, 64-bit. No administrator needed.

1. Download `Quanta-…-setup.exe` and open it.
2. Windows may say *"Windows protected your PC"*, because the installer has no paid signature. Click **More info** → **Run anyway**.
3. Open **Quanta** from the Start menu.

Update: install the new version over the old one. Your data stays. Remove: **Settings → Apps → Quanta**.

## Linux

64-bit (x86_64), about as new as Ubuntu 22.04 or later.

**AppImage** (any distribution):

```bash
chmod +x Quanta-*-x86_64.AppImage
./Quanta-*-x86_64.AppImage
```

It uses the system's WebKitGTK 4.1. If it is missing, Quanta shows the command to install it:

| | |
|---|---|
| Ubuntu / Debian | `sudo apt install libwebkit2gtk-4.1-0 gstreamer1.0-plugins-good ocl-icd-libopencl1` |
| Fedora | `sudo dnf install webkit2gtk4.1 gstreamer1-plugins-good ocl-icd` |
| Arch | `sudo pacman -S webkit2gtk-4.1 gst-plugins-good ocl-icd` |

**Ubuntu / Debian** and **Fedora** can use the packages instead, which bring what is needed:

```bash
sudo apt install ./Quanta*.deb      # Ubuntu, Debian
sudo dnf install ./Quanta*.rpm      # Fedora
```

## Android

Android 10 or newer, phone or tablet. The app connects to a computer of the lab that has Quanta; it is not used alone.

1. Open `Quanta-….apk` on the phone.
2. Android asks to allow installing apps from this source. Allow it and go back.
3. Open Quanta and scan the QR code shown by the lab's computer, or type the code (see below).

## First use

The first screen asks how you will use Quanta on this computer:

- **Start on this computer**: a notebook of your own, or the first computer of a new lab. Create your account, and that's it.
- **Join a lab that already uses Quanta**: type the code shown on the lab's computer.

### Connecting other computers and phones

1. On the computer that keeps everything (the **hub**), open **Administration → Devices** and turn on the connection.
2. Click **Connect a device**. On the phone, scan the QR code; on a computer, type the code.
3. Leave the hub on. The others find it on the same Wi-Fi.

To use it from outside the lab, turn on the option for that on the same screen. If a device can't get in, the firewall of the hub is the usual reason: the screen shows how to allow Quanta.

## Where the data is

| | |
|---|---|
| Windows | `%APPDATA%\io.github.mey3rnery.quanta` |
| Linux (app) | `~/.local/share/io.github.mey3rnery.quanta` |
| Command line | `~/.local/share/quanta` |
| Docker | the `pgdata` and `files` volumes |

Quanta makes a backup every day in the `backups` folder inside it. Copy them to another disk: a backup on the same computer does not survive that computer.

## Server with Docker

Optional, for a lab or university server that people open in the browser.

```bash
git clone https://github.com/Mey3rnery/quanta.git && cd quanta
cp .env.example .env                 # choose POSTGRES_PASSWORD
docker compose up -d
docker compose exec app quanta create-user ana --role admin --name "Ana"
```

Open `http://<server>:8642`. On the internet, put it behind an HTTPS proxy (Caddy, Nginx, Traefik) and set `QUANTA_COOKIE_SECURE=true` and `QUANTA_PUBLIC_URL` in `.env`. Microphone, camera and the pen only work fully over HTTPS.

## Commands

To run from the source code you need [uv](https://docs.astral.sh/uv/) and Node 22:

```bash
git clone https://github.com/Mey3rnery/quanta.git && cd quanta
uv sync
cd frontend && npm install && npm run build && cd ..
```

| Command | |
|---|---|
| `uv run quanta serve` | starts Quanta at http://127.0.0.1:8642 |
| `uv run quanta serve --host 0.0.0.0 --https-port 8743` | also for other devices on the network, with HTTPS |
| `uv run quanta create-user ana --role admin` | creates a person (`admin`, `manager`, `member` or `guest`); asks for the password |
| `uv run quanta backup` | makes a backup now |
| `uv run quanta restore file.zip` | brings a backup back (stop Quanta first) |
| `uv run quanta --data-dir FOLDER serve` | keeps the data in another folder |
| `uv run python scripts/demo.py` | a demo with two labs, password `demo1234` (does not touch your data) |
| `uv run pytest` | the tests |

With Docker, write `docker compose exec app` before `quanta`.
