"""Builds the project's website (GitHub Pages) in English (/) and Portuguese (/pt/).

    python3 site/build.py _site        writes the site to _site (only the standard library)

The pictures come from docs/images (the same ones as the README) and the downloads from the latest release on GitHub,
read when the site is built: the workflow `pages.yml` builds it again on every push and every published release.
All the text is here, in TEXT: change both languages together."""

import html
import json
import os
import shutil
import sys
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
REPO = "Mey3rnery/quanta"
GH = f"https://github.com/{REPO}"
SITE = "https://mey3rnery.github.io/quanta/"

TEXT = {
    "en": {
        "lang": "en", "other": "pt", "other_name": "Português",
        "title": "Quanta: lab notebook and lab manager",
        "description": "Free and open source lab notebook (ELN) and lab manager for physics, chemistry and materials groups. "
                       "Write, draw, measure, book, calculate and buy, all in one place, on your own computers.",
        "nav": [("#notebook", "Notebook"), ("#data", "Data"), ("#lab", "Lab"), ("#who", "Who it's for"), ("#download", "Download")],
        "tagline": "The lab notebook and lab manager for physics, chemistry and materials groups.",
        "sub": "Write, draw, measure, book, calculate and buy, all in one place. On your own computers.",
        "download": "Download", "download_for": "Download for {os}", "all_downloads": "All downloads",
        "github": "Source code",
        "cover_alt": "Quanta on a computer, a tablet and a phone",
        "pillars": [
            ("free", "Free and open source", "No account, no subscription, no cloud required."),
            ("lock", "Your data stays with you", "One computer of the lab keeps everything; the others connect to it with a code, and the connection is encrypted."),
            ("globe", "English and Portuguese", "Light and dark themes, on the computer, the tablet and the phone."),
        ],
        "made_up": "Every picture here uses a made-up laboratory: people, shops, prices and samples don't exist.",
        "notebook_h": "A notebook made for science",
        "notebook_p": "Pages inside pages, with formulas, tables, charts from your measurements and links to the sample you used. "
                      "It saves by itself, and every version is kept and chained by a SHA-256 hash, so changes can't be hidden.",
        "notebook_alt": "A notebook page with a goal, the synthesis and linked samples",
        "notebook_cards": [
            ("page-table", "Small databases inside the page", "Table, board, calendar or cards, with formulas and uncertainties."),
            ("page-dark", "Live charts and formulas", "Also in dark mode. You can write by hand over a chart."),
        ],
        "hand_h": "Write by hand",
        "hand_p": "A notebook for the pen: pressure, highlighter, eraser, lasso and ruled, squared or dotted paper. Made for tablets with a pen.",
        "hand_alt": "A handwritten page with a sketch of a measurement",
        "book_h": "Book instruments without fighting over them",
        "book_p": "A week at a glance. Technicians approve requests, people without training can't book, and there are repeated bookings and a waiting list.",
        "book_alt": "The week of an X-ray diffractometer, full of bookings",
        "data_h": "Drop the file, get the chart",
        "data_p": "XRD, SQUID/PPMS, Raman, electron microscopy, electrochemistry, spectra, CSV… and the output of Quantum ESPRESSO and VASP. No editing files, no renaming.",
        "data_alt": "Band structure of silicon with orbital weights and the density of states alongside",
        "data_cards": [
            ("fermi", "Fermi surfaces, charge density and crystals in 3D", ""),
            ("xrd", "Diffractograms", "With fits, peaks and crystallite size."),
            ("tools", "DFT inputs from a CIF", "Cell, k path and files ready to run."),
            ("phonons", "Phonons, effective mass, equation of state", "Convergence tests and Monte Carlo, too."),
        ],
        "plan_h": "Plan the research",
        "plan_p": "Steps, dependencies and deadlines, with a PERT diagram, a Gantt chart, the critical path and a forecast of when it ends.",
        "plan_alt": "The schedule of a research project",
        "chat_h": "Talk where the work is",
        "chat_p": "Groups and direct messages with formulas, code with comments on each line, files, polls, voice and events.",
        "chat_alt": "A group conversation about a measurement",
        "lab_h": "Run the lab",
        "lab_p": "Everything a lab needs to keep going, in the same app as the notebook.",
        "lab_cards": [
            ("home-lab", "What needs attention today", "For students, technicians and heads."),
            ("inventory", "Inventory", "GHS hazards, expiry dates, QR labels and warnings about incompatible chemicals."),
            ("sample", "Family tree of each sample", "Where it came from and what was made of it."),
            ("gas", "Gases and cryogenics", "Says when the cylinder will run out."),
            ("budget", "Budgets", "Prices compared and one PDF to send (the paperwork follows Brazilian public universities)."),
            ("pert", "And more", "Maintenance, trainings, safety, seminars, cluster hours, e-mail and grants."),
        ],
        "pocket_h": "In your pocket",
        "pocket_p": "The Android app writes even far from the lab's computer and sends everything when it comes back.",
        "pocket_alt": "Quanta on the phone: home, chat, bookings and a page in dark mode",
        "who_h": "Made for every kind of lab",
        "who": [
            ("flask", "Chemists", ["Reagents with GHS hazards and expiry dates", "Warnings about chemicals stored together", "Stock that goes down as the notebook uses it", "Waste bottles and safety records"]),
            ("magnet", "Experimental physicists", ["Booking of instruments, with training required", "SQUID, PPMS, XRD, Raman and microscopy files", "Balances and instruments read by the app", "Gas cylinders and cryogenic liquids"]),
            ("cpu", "Theorists and computational", ["Quantum ESPRESSO and VASP outputs become charts", "Bands, DOS, phonons, Fermi surfaces, 3D", "DFT inputs ready to run, with Slurm scripts", "Monte Carlo and cluster hours"]),
        ],
        "how_h": "How it works",
        "how": [
            ("1", "Install on one computer", "It works alone, with no server and no internet."),
            ("2", "Make it the lab's hub", "The other computers and phones join with a pairing code. The connection is encrypted, also from outside the lab."),
            ("3", "Keep writing anywhere", "Away from the hub the notebook keeps working, and everything is sent when it comes back."),
        ],
        "dl_h": "Download",
        "dl_p": "Start with the computer app: it works alone, and it can become the lab's hub later.",
        "dl_version": "Version {v}, released on {d}",
        "dl_items": {
            "windows": ("Windows", "10 and 11", "install.md#windows"),
            "linux": ("Linux", "AppImage, .deb or .rpm", "install.md#linux"),
            "android": ("Android", "10 or newer", "install.md#android"),
            "server": ("Server", "Optional, with Docker", "install.md#server-with-docker"),
        },
        "how_install": "How to install", "server_btn": "Server guide", "checksums": "SHA-256 checksums",
        "good_h": "Good to know",
        "good": [
            "The installers are not signed with a paid certificate, so Windows and Android ask for confirmation. The install guide shows what to click.",
            "There is no macOS or iOS app yet. With a server, both can use Quanta in the browser.",
            "Away from the hub only the notebook works; chat, bookings and stock wait for it.",
            "Keep backups. Quanta makes one a day by itself, on the same computer: copy it somewhere else from time to time.",
        ],
        "help_h": "Help to build it",
        "help_p": "Found a problem or have an idea? Tell us. Want to write code, translate or test? Everyone is welcome.",
        "issue": "Report a problem", "contribute": "How to contribute",
        "cite_h": "Cite", "cite_p": "If Quanta helped your research, use <b>Cite this repository</b> on the GitHub page.",
        "license": "Free software under the AGPL-3.0 license: use it, study it, change it and share it.",
        "docs": "docs/install.md",
        "close": "Close",
    },
    "pt": {
        "lang": "pt-BR", "other": "en", "other_name": "English",
        "title": "Quanta: caderno e gestor de laboratório",
        "description": "Caderno de laboratório eletrônico e gestor de laboratório, livre e gratuito, para grupos de física, química e materiais. "
                       "Escreva, desenhe, meça, reserve, calcule e compre, tudo num lugar só, nos seus computadores.",
        "nav": [("#notebook", "Caderno"), ("#data", "Dados"), ("#lab", "Laboratório"), ("#who", "Para quem"), ("#download", "Baixar")],
        "tagline": "O caderno e o gestor de laboratório para grupos de física, química e materiais.",
        "sub": "Escreva, desenhe, meça, reserve, calcule e compre, tudo num lugar só. Nos seus computadores.",
        "download": "Baixar", "download_for": "Baixar para {os}", "all_downloads": "Todos os arquivos",
        "github": "Código-fonte",
        "cover_alt": "O Quanta no computador, no tablet e no celular",
        "pillars": [
            ("free", "Livre e gratuito", "Sem conta, sem assinatura e sem depender de nuvem."),
            ("lock", "Os dados ficam com você", "Um computador do laboratório guarda tudo; os outros se conectam a ele com um código, e a conexão é criptografada."),
            ("globe", "Em português e inglês", "Tema claro e escuro, no computador, no tablet e no celular."),
        ],
        "made_up": "Todas as imagens usam um laboratório inventado: pessoas, lojas, preços e amostras não existem.",
        "notebook_h": "Um caderno feito para ciência",
        "notebook_p": "Páginas dentro de páginas, com fórmulas, tabelas, gráficos das suas medidas e ligação com a amostra usada. "
                      "Ele salva sozinho, e cada versão fica guardada e encadeada por um código SHA-256: nenhuma mudança passa escondida.",
        "notebook_alt": "Página do caderno com objetivo, síntese e amostras ligadas",
        "notebook_cards": [
            ("page-table", "Pequenas bases dentro da página", "Tabela, quadro, calendário ou cartões, com contas e incertezas."),
            ("page-dark", "Gráficos e fórmulas", "Também no tema escuro. Dá para escrever à mão em cima do gráfico."),
        ],
        "hand_h": "Escreva à mão",
        "hand_p": "Um caderno para a caneta: pressão, marca-texto, borracha, laço e papel pautado, quadriculado ou pontilhado. Feito para tablets com caneta.",
        "hand_alt": "Folha escrita à mão com o esboço de uma medida",
        "book_h": "Reserve equipamentos sem confusão",
        "book_p": "A semana inteira num olhar. O técnico aprova os pedidos, quem não tem treinamento não reserva, e há reservas repetidas e lista de espera.",
        "book_alt": "A semana de um difratômetro de raios X, cheia de reservas",
        "data_h": "Solte o arquivo e receba o gráfico",
        "data_p": "XRD, SQUID/PPMS, Raman, microscopia eletrônica, eletroquímica, espectros, CSV… e as saídas do Quantum ESPRESSO e do VASP. Sem editar nem renomear arquivos.",
        "data_alt": "Bandas do silício com o peso dos orbitais e a densidade de estados ao lado",
        "data_cards": [
            ("fermi", "Superfícies de Fermi, densidade de carga e cristais em 3D", ""),
            ("xrd", "Difratogramas", "Com ajustes, picos e tamanho de cristalito."),
            ("tools", "Entradas de DFT a partir de um CIF", "Célula, caminho k e arquivos prontos para rodar."),
            ("phonons", "Fônons, massa efetiva, equação de estado", "E também convergência e Monte Carlo."),
        ],
        "plan_h": "Planeje a pesquisa",
        "plan_p": "Etapas, dependências e prazos, com diagrama PERT, cronograma, caminho crítico e previsão de quando termina.",
        "plan_alt": "O cronograma de um projeto de pesquisa",
        "chat_h": "Converse onde o trabalho está",
        "chat_p": "Grupos e mensagens diretas com fórmulas, código comentado linha por linha, arquivos, enquetes, voz e eventos.",
        "chat_alt": "Conversa do grupo sobre uma medida",
        "lab_h": "Cuide do laboratório",
        "lab_p": "Tudo o que o laboratório precisa para andar, no mesmo app do caderno.",
        "lab_cards": [
            ("home-lab", "O que precisa de atenção hoje", "Para alunos, técnicos e chefes."),
            ("inventory", "Inventário", "Perigos GHS, validade, etiquetas com QR e aviso de produtos incompatíveis."),
            ("sample", "Árvore de cada amostra", "De onde veio e o que foi feito com ela."),
            ("gas", "Gases e criogenia", "Diz quando o cilindro vai acabar."),
            ("budget", "Orçamentos", "Preços comparados e um PDF só para enviar (os documentos seguem a UFES)."),
            ("pert", "E mais", "Manutenção, treinamentos, segurança, seminários, horas de cluster, e-mail e verbas."),
        ],
        "pocket_h": "No bolso",
        "pocket_p": "No app de Android dá para escrever até longe do computador do laboratório: ele envia tudo quando o encontra de novo.",
        "pocket_alt": "O Quanta no celular: início, conversa, reservas e uma página no tema escuro",
        "who_h": "Feito para todo tipo de laboratório",
        "who": [
            ("flask", "Químicos", ["Reagentes com perigos GHS e validade", "Aviso de produtos guardados juntos", "Estoque que baixa conforme o caderno usa", "Frascos de resíduo e registros de segurança"]),
            ("magnet", "Físicos experimentais", ["Reserva de equipamentos, com treinamento exigido", "Arquivos de SQUID, PPMS, XRD, Raman e microscopia", "Balanças e instrumentos lidos pelo app", "Cilindros de gás e líquidos criogênicos"]),
            ("cpu", "Teóricos e computacionais", ["Saídas do Quantum ESPRESSO e do VASP viram gráfico", "Bandas, DOS, fônons, superfícies de Fermi, 3D", "Entradas de DFT prontas, com roteiro do Slurm", "Monte Carlo e horas de cluster"]),
        ],
        "how_h": "Como funciona",
        "how": [
            ("1", "Instale num computador", "Ele funciona sozinho, sem servidor e sem internet."),
            ("2", "Faça dele o hub do laboratório", "Os outros computadores e celulares entram com um código. A conexão é criptografada, até de fora do laboratório."),
            ("3", "Continue escrevendo em qualquer lugar", "Longe do hub o caderno continua funcionando, e tudo é enviado quando ele volta."),
        ],
        "dl_h": "Baixar",
        "dl_p": "Comece pelo app de computador: ele funciona sozinho e depois pode virar o hub do laboratório.",
        "dl_version": "Versão {v}, lançada em {d}",
        "dl_items": {
            "windows": ("Windows", "10 e 11", "instalar.md#windows"),
            "linux": ("Linux", "AppImage, .deb ou .rpm", "instalar.md#linux"),
            "android": ("Android", "10 ou mais novo", "instalar.md#android"),
            "server": ("Servidor", "Opcional, com Docker", "instalar.md#servidor-com-docker"),
        },
        "how_install": "Como instalar", "server_btn": "Guia do servidor", "checksums": "Somas SHA-256",
        "good_h": "Bom saber",
        "good": [
            "Os instaladores não têm assinatura paga, por isso o Windows e o Android pedem confirmação. O guia de instalação mostra onde clicar.",
            "Ainda não há app para macOS nem iOS. Com um servidor, os dois usam o Quanta pelo navegador.",
            "Longe do hub só o caderno funciona; conversas, reservas e estoque esperam por ele.",
            "Guarde cópias de segurança. O Quanta faz uma por dia, no mesmo computador: copie para outro lugar de vez em quando.",
        ],
        "help_h": "Ajude a construir",
        "help_p": "Achou um problema ou tem uma ideia? Conte para a gente. Quer programar, traduzir ou testar? Toda ajuda é bem-vinda.",
        "issue": "Contar um problema", "contribute": "Como contribuir",
        "cite_h": "Citar", "cite_p": "Se o Quanta ajudou na sua pesquisa, use <b>Cite this repository</b> na página do GitHub.",
        "license": "Software livre sob a licença AGPL-3.0: use, estude, mude e compartilhe.",
        "docs": "docs/instalar.md",
        "close": "Fechar",
    },
}


# Simple line icons (SVG): emoji fonts are missing on many computers.
_I = {
    "free": '<path d="M20 12v9H4v-9M2 7h20v5H2zM12 21V7M12 7H7.5a2.5 2.5 0 1 1 0-5C11 2 12 7 12 7zM12 7h4.5a2.5 2.5 0 1 0 0-5C13 2 12 7 12 7z"/>',
    "lock": '<rect x="4" y="11" width="16" height="10" rx="2"/><path d="M8 11V7a4 4 0 0 1 8 0v4"/>',
    "globe": '<circle cx="12" cy="12" r="9"/><path d="M3 12h18M12 3a14 14 0 0 1 0 18M12 3a14 14 0 0 0 0 18"/>',
    "flask": '<path d="M9 3h6M10 3v6L4.5 19a1.5 1.5 0 0 0 1.3 2h12.4a1.5 1.5 0 0 0 1.3-2L14 9V3M7 15h10"/>',
    "magnet": '<path d="M5 3h4v8a3 3 0 0 0 6 0V3h4v8a7 7 0 0 1-14 0zM5 7h4M15 7h4"/>',
    "cpu": '<rect x="6" y="6" width="12" height="12" rx="2"/><rect x="9.5" y="9.5" width="5" height="5"/><path d="M9 2v4M15 2v4M9 18v4M15 18v4M2 9h4M2 15h4M18 9h4M18 15h4"/>',
    "windows": '<path d="M3 5.5 10.5 4.5v7H3zM12 4.3 21 3v8.5h-9zM3 12.5h7.5v7L3 18.5zM12 12.5h9V21l-9-1.3z"/>',
    "linux": '<rect x="3" y="4" width="18" height="16" rx="2"/><path d="m7 9 3 3-3 3M12 15h5"/>',
    "android": '<path d="M5 16V11a7 7 0 0 1 14 0v5zM8 5 6.5 3M16 5l1.5-2M5 16h14v2a2 2 0 0 1-2 2H7a2 2 0 0 1-2-2z"/><circle cx="9.5" cy="10" r=".6"/><circle cx="14.5" cy="10" r=".6"/>',
    "server": '<rect x="3" y="4" width="18" height="7" rx="1.5"/><rect x="3" y="13" width="18" height="7" rx="1.5"/><path d="M7 7.5h.01M7 16.5h.01"/>',
}


def icon(name):
    return (f'<svg class="icon" viewBox="0 0 24 24" width="28" height="28" fill="none" stroke="currentColor" stroke-width="1.7" '
            f'stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">{_I[name]}</svg>')


def latest():
    """The latest published release: version, date and the file of each system (None if GitHub doesn't answer)."""
    req = urllib.request.Request(f"https://api.github.com/repos/{REPO}/releases/latest", headers={"Accept": "application/vnd.github+json"})
    if os.environ.get("GITHUB_TOKEN"):
        req.add_header("Authorization", f"Bearer {os.environ['GITHUB_TOKEN']}")
    try:
        with urllib.request.urlopen(req, timeout=20) as r:
            rel = json.load(r)
    except Exception as e:  # the site still works: the buttons go to the Releases page
        print("sem a versão mais recente:", e)
        return None
    files = {a["name"]: (a["browser_download_url"], a["size"]) for a in rel["assets"]}
    pick = lambda end: next(((n, *files[n]) for n in files if n.endswith(end)), None)
    return {
        "version": rel["tag_name"].lstrip("v"), "date": rel["published_at"][:10],
        "windows": [pick("setup.exe")], "linux": [pick(".AppImage"), pick(".deb"), pick(".rpm")],
        "android": [pick(".apk")], "sums": pick("SHA256SUMS.txt"),
    }


def mb(size):
    return f"{size / 1e6:.0f} MB"


def page(lang, rel):
    t = TEXT[lang]
    e = html.escape
    img = lambda name: f"images/{'pt' if lang == 'pt' else 'en'}/{name}.webp"
    up = "../" if lang == "pt" else ""
    here = "pt/" if lang == "pt" else ""
    other = "" if lang == "pt" else "pt/"
    doc = lambda path: f"{GH}/blob/main/docs/{path}"

    def shot(name, alt, cls="shot"):
        return f'<img class="{cls}" src="{up}{img(name)}" alt="{e(alt)}" loading="lazy" decoding="async">'

    def section(id_, h, p, name, alt, flip=False):
        return f"""
<section class="feature{' flip' if flip else ''}" id="{id_}">
  <div class="wrap">
    <div class="copy"><h2>{e(h)}</h2><p>{e(p)}</p></div>
    {shot(name, alt)}
  </div>
</section>"""

    def cards(items, cols=2):
        return f'<div class="cards c{cols}">' + "".join(
            f'<figure>{shot(n, h)}<figcaption><b>{e(h)}</b>{(" " + e(d)) if d else ""}</figcaption></figure>' for n, h, d in items) + "</div>"

    def dl(key):
        name, sub, guide = t["dl_items"][key]
        if key == "server":
            buttons = f'<a class="btn ghost" href="{doc(guide)}">{e(t["server_btn"])}</a>'
        elif rel and all(rel[key]):
            buttons = "".join(f'<a class="btn{" ghost" if i else ""}" href="{u}" data-file>{e(n.rsplit(".", 1)[-1] if key == "linux" else t["download"])}'
                              f' <small>{mb(s)}</small></a>' for i, (n, u, s) in enumerate(rel[key]))
        else:
            buttons = f'<a class="btn" href="{GH}/releases/latest">{e(t["download"])}</a>'
        return f"""<div class="dl" data-os="{key}"><div class="dl-icon">{icon(key)}</div><h3>{e(name)}</h3><p>{e(sub)}</p>
<div class="dl-btns">{buttons}</div><a class="small" href="{doc(guide)}">{e(t["how_install"])} →</a></div>"""

    primary = {k: rel[k][0][1] for k in ("windows", "linux", "android")} if rel and all(rel["windows"] + rel["linux"] + rel["android"]) else {}
    version = (f'<p class="version">{e(t["dl_version"].format(v=rel["version"], d=rel["date"]))}'
               f' · <a href="{rel["sums"][1]}">{e(t["checksums"])}</a></p>') if rel and rel["sums"] else ""

    return f"""<!DOCTYPE html>
<html lang="{t['lang']}">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{e(t['title'])}</title>
<meta name="description" content="{e(t['description'])}">
<link rel="canonical" href="{SITE}{here}">
<link rel="alternate" hreflang="en" href="{SITE}">
<link rel="alternate" hreflang="pt-BR" href="{SITE}pt/">
<meta property="og:type" content="website">
<meta property="og:title" content="{e(t['title'])}">
<meta property="og:description" content="{e(t['description'])}">
<meta property="og:url" content="{SITE}{here}">
<meta property="og:image" content="{SITE}{img('cover').replace('.webp', '.png')}">
<meta name="twitter:card" content="summary_large_image">
<meta name="theme-color" content="#4c6ef5">
<link rel="icon" href="{up}favicon.svg" type="image/svg+xml">
<link rel="apple-touch-icon" href="{up}apple-touch-icon.png">
<link rel="stylesheet" href="{up}style.css">
</head>
<body>
<header class="top">
  <div class="wrap">
    <a class="brand" href="#"><img src="{up}icon-192.png" alt="" width="28" height="28"> Quanta</a>
    <nav>{"".join(f'<a href="{h}">{e(x)}</a>' for h, x in t['nav'])}</nav>
    <div class="right">
      <a class="lang" href="{up}{other}" data-lang="{t['other']}">{e(t['other_name'])}</a>
      <a class="gh" href="{GH}" aria-label="GitHub"><svg viewBox="0 0 16 16" width="20" height="20" aria-hidden="true"><path fill="currentColor" d="M8 0C3.58 0 0 3.58 0 8c0 3.54 2.29 6.53 5.47 7.59.4.07.55-.17.55-.38 0-.19-.01-.82-.01-1.49-2.01.37-2.53-.49-2.69-.94-.09-.23-.48-.94-.82-1.13-.28-.15-.68-.52-.01-.53.63-.01 1.08.58 1.23.82.72 1.21 1.87.87 2.33.66.07-.52.28-.87.51-1.07-1.78-.2-3.64-.89-3.64-3.95 0-.87.31-1.59.82-2.15-.08-.2-.36-1.02.08-2.12 0 0 .67-.21 2.2.82.64-.18 1.32-.27 2-.27.68 0 1.36.09 2 .27 1.53-1.04 2.2-.82 2.2-.82.44 1.1.16 1.92.08 2.12.51.56.82 1.27.82 2.15 0 3.07-1.87 3.75-3.65 3.95.29.25.54.73.54 1.48 0 1.07-.01 1.93-.01 2.2 0 .21.15.46.55.38A8.013 8.013 0 0016 8c0-4.42-3.58-8-8-8z"/></svg></a>
    </div>
  </div>
</header>

<section class="hero">
  <div class="wrap">
    <img class="logo" src="{up}icon-512.png" alt="" width="84" height="84">
    <h1>Quanta</h1>
    <p class="tagline">{e(t['tagline'])}</p>
    <p class="sub">{e(t['sub'])}</p>
    <div class="cta">
      <a class="btn big" id="main-dl" href="#download" data-template="{e(t['download_for'])}" data-links='{json.dumps(primary)}'>{e(t['download'])}</a>
      <a class="btn big glass" href="{GH}">{e(t['github'])}</a>
    </div>
    {f'<p class="version-hero">v{rel["version"]} · Windows · Linux · Android</p>' if rel else ''}
    <img class="cover" src="{up}{img('cover')}" alt="{e(t['cover_alt'])}" width="2400" height="1380" fetchpriority="high">
  </div>
</section>

<section class="pillars">
  <div class="wrap">
    {"".join(f'<div><span class="badge">{icon(i)}</span><h3>{e(h)}</h3><p>{e(p)}</p></div>' for i, h, p in t['pillars'])}
  </div>
</section>

{section("notebook", t['notebook_h'], t['notebook_p'], "page", t['notebook_alt'])}
<section class="grid-sec"><div class="wrap">{cards(t['notebook_cards'])}</div></section>
{section("hand", t['hand_h'], t['hand_p'], "handwriting-2", t['hand_alt'], flip=True)}
{section("book", t['book_h'], t['book_p'], "bookings", t['book_alt'])}
{section("data", t['data_h'], t['data_p'], "bands", t['data_alt'], flip=True)}
<section class="grid-sec"><div class="wrap">{cards(t['data_cards'])}</div></section>
{section("plan", t['plan_h'], t['plan_p'], "gantt", t['plan_alt'])}
{section("chat", t['chat_h'], t['chat_p'], "chat", t['chat_alt'], flip=True)}

<section class="grid-sec tinted" id="lab">
  <div class="wrap">
    <div class="center"><h2>{e(t['lab_h'])}</h2><p>{e(t['lab_p'])}</p></div>
    {cards(t['lab_cards'], 3)}
  </div>
</section>

<section class="pocket">
  <div class="wrap center">
    <h2>{e(t['pocket_h'])}</h2><p>{e(t['pocket_p'])}</p>
    {shot("phones", t['pocket_alt'], "wide")}
  </div>
</section>

<section class="who" id="who">
  <div class="wrap">
    <h2 class="center">{e(t['who_h'])}</h2>
    <div class="who-grid">
      {"".join(f'<div class="who-card"><span class="badge">{icon(i)}</span><h3>{e(h)}</h3><ul>' + "".join(f"<li>{e(x)}</li>" for x in xs) + "</ul></div>" for i, h, xs in t['who'])}
    </div>
  </div>
</section>

<section class="how">
  <div class="wrap">
    <h2 class="center">{e(t['how_h'])}</h2>
    <ol class="steps">
      {"".join(f'<li><span class="num">{n}</span><h3>{e(h)}</h3><p>{e(p)}</p></li>' for n, h, p in t['how'])}
    </ol>
  </div>
</section>

<section class="download" id="download">
  <div class="wrap">
    <h2 class="center">{e(t['dl_h'])}</h2>
    <p class="center">{e(t['dl_p'])}</p>
    <div class="dl-grid">
      {dl("windows")}{dl("linux")}{dl("android")}{dl("server")}
    </div>
    {version}
    <div class="good">
      <h3>{e(t['good_h'])}</h3>
      <ul>{"".join(f"<li>{e(x)}</li>" for x in t['good'])}</ul>
    </div>
  </div>
</section>

<section class="help">
  <div class="wrap center">
    <h2>{e(t['help_h'])}</h2>
    <p>{e(t['help_p'])}</p>
    <div class="cta">
      <a class="btn" href="{GH}/issues/new/choose">{e(t['issue'])}</a>
      <a class="btn ghost" href="{GH}/blob/main/CONTRIBUTING.md">{e(t['contribute'])}</a>
    </div>
  </div>
</section>

<footer>
  <div class="wrap">
    <p><b>{e(t['cite_h'])}.</b> {t['cite_p']}</p>
    <p>{e(t['license'])} <a href="{GH}/blob/main/LICENSE">AGPL-3.0</a> · <a href="{GH}">GitHub</a></p>
    <p class="muted">{e(t['made_up'])}</p>
  </div>
</footer>

<dialog id="zoom"><button type="button" aria-label="{e(t['close'])}">✕</button><img alt=""></dialog>
<script src="{up}site.js" defer></script>
</body>
</html>
"""


def main():
    out = Path(sys.argv[1] if len(sys.argv) > 1 else "_site").resolve()
    if out.exists():
        shutil.rmtree(out)
    here = Path(__file__).resolve().parent
    out.mkdir(parents=True)
    for f in ("style.css", "site.js"):
        shutil.copy(here / f, out / f)
    for f in ("favicon.svg", "icon-192.png", "icon-512.png", "apple-touch-icon.png"):
        shutil.copy(ROOT / "frontend/public" / f, out / f)
    shutil.copytree(ROOT / "docs/images", out / "images")
    try:  # the preview of links (WhatsApp, Telegram, e-mail) doesn't take WebP everywhere
        from PIL import Image
        for lang in ("en", "pt"):
            im = Image.open(out / f"images/{lang}/cover.webp").convert("RGB")
            im.thumbnail((1200, 1200))
            im.save(out / f"images/{lang}/cover.png", optimize=True)
    except ImportError:
        print("sem Pillow: a prévia dos links fica sem imagem")
    rel = latest()
    (out / "index.html").write_text(page("en", rel), encoding="utf-8")
    (out / "pt").mkdir()
    (out / "pt/index.html").write_text(page("pt", rel), encoding="utf-8")
    (out / ".nojekyll").write_text("")
    print("site em", out, "· versão", rel["version"] if rel else "desconhecida")


if __name__ == "__main__":
    main()
