<div align="center">

<img src="frontend/public/icon-512.png" width="92" alt="">

# Quanta

**The lab notebook and lab manager for physics, chemistry and materials groups.**<br>
Write, draw, measure, book, calculate and buy, all in one place. On your own computers.

[![Tests](https://github.com/Mey3rnery/quanta/actions/workflows/tests.yml/badge.svg?branch=main)](https://github.com/Mey3rnery/quanta/actions/workflows/tests.yml)
[![Release](https://img.shields.io/github/v/release/Mey3rnery/quanta?color=3b5bdb)](https://github.com/Mey3rnery/quanta/releases/latest)
[![License: AGPL v3](https://img.shields.io/badge/license-AGPL--3.0-5f3dc4)](LICENSE)
![Windows](https://img.shields.io/badge/Windows-10%20%7C%2011-3b5bdb)
![Linux](https://img.shields.io/badge/Linux-AppImage%20%7C%20deb%20%7C%20rpm-3b5bdb)
![Android](https://img.shields.io/badge/Android-10%2B-3b5bdb)

**[⬇️ Download](../../releases/latest)** · **[Website](https://mey3rnery.github.io/quanta/)** · **[Install guide](docs/install.md)** · **[Português](README.pt-BR.md)**

<img src="docs/images/en/cover.webp" alt="Quanta on a computer, a tablet and a phone">

</div>

- 🆓 **Free and open source.** No account, no subscription, no cloud required.
- 🔒 **Your data stays with you.** One computer of the lab keeps everything; the others connect to it with a code, and the connection is encrypted.
- 🌍 **English and Portuguese**, light and dark.

<sub>Every picture here uses a made-up laboratory: people, shops, prices and samples don't exist.</sub>

## A notebook made for science

Pages inside pages, with formulas, tables, charts from your measurements and links to the sample you used. It saves by itself, and every version is kept and chained by a SHA-256 hash, so changes can't be hidden.

<img src="docs/images/en/page.webp" alt="A notebook page with a goal, the synthesis and linked samples">

<table>
<tr>
<td width="50%"><img src="docs/images/en/page-table.webp" alt="A small database inside the page"><br><b>Small databases inside the page</b>: table, board, calendar or cards, with formulas and uncertainties.</td>
<td width="50%"><img src="docs/images/en/page-dark.webp" alt="The same page in dark mode"><br><b>Live charts and formulas</b>, also in dark mode. You can write by hand over a chart.</td>
</tr>
</table>

### Write by hand

A notebook for the pen: pressure, highlighter, eraser, lasso and ruled, squared or dotted paper. Made for tablets with a pen.

<img src="docs/images/en/handwriting-2.webp" alt="A handwritten page with a sketch of a measurement">

## Book instruments without fighting over them

A week at a glance. Technicians approve requests, people without training can't book, and there are repeated bookings and a waiting list.

<img src="docs/images/en/bookings.webp" alt="The week of an X-ray diffractometer, full of bookings">

## Drop the file, get the chart

XRD, SQUID/PPMS, Raman, electron microscopy, electrochemistry, spectra, CSV… and the output of Quantum ESPRESSO and VASP. No editing files, no renaming.

<img src="docs/images/en/bands.webp" alt="Band structure of silicon with orbital weights and the density of states alongside">

<table>
<tr>
<td width="50%"><img src="docs/images/en/fermi.webp" alt="Fermi surface of lead in 3D"><br><b>Fermi surfaces, charge density and crystals in 3D</b></td>
<td width="50%"><img src="docs/images/en/xrd.webp" alt="An X-ray diffractogram"><br><b>Diffractograms</b> with fits, peaks and crystallite size</td>
</tr>
<tr>
<td><img src="docs/images/en/tools.webp" alt="Generating a Quantum ESPRESSO input"><br><b>DFT inputs</b> from a CIF: cell, k path and files ready to run</td>
<td><img src="docs/images/en/phonons.webp" alt="Phonon dispersion of silicon"><br><b>Phonons, effective mass, equation of state, convergence, Monte Carlo</b></td>
</tr>
</table>

## Plan the research

Steps, dependencies and deadlines, with a PERT diagram, a Gantt chart, the critical path and a forecast of when it ends.

<img src="docs/images/en/gantt.webp" alt="The schedule of a research project">

## Talk where the work is

Groups and direct messages with formulas, code with comments on each line, files, polls, voice and events.

<img src="docs/images/en/chat.webp" alt="A group conversation about a measurement">

## Run the lab

<table>
<tr>
<td width="50%"><img src="docs/images/en/home-lab.webp" alt="The day of the laboratory"><br><b>What needs attention today</b>, for students, technicians and heads</td>
<td width="50%"><img src="docs/images/en/inventory.webp" alt="The inventory of chemicals"><br><b>Inventory</b> with GHS hazards, expiry dates, QR labels and warnings about incompatible chemicals</td>
</tr>
<tr>
<td><img src="docs/images/en/sample.webp" alt="The family tree of a sample"><br><b>Family tree of each sample</b>: where it came from and what was made of it</td>
<td><img src="docs/images/en/gas.webp" alt="The pressure of a gas cylinder over a month"><br><b>Gases and cryogenics</b>: says when the cylinder will run out</td>
</tr>
<tr>
<td><img src="docs/images/en/budget.webp" alt="A budget with three prices"><br><b>Budgets</b> with prices compared and one PDF to send (the paperwork follows Brazilian public universities)</td>
<td><img src="docs/images/en/pert.webp" alt="The PERT diagram of a project"><br><b>And more</b>: maintenance, trainings, safety, seminars, cluster hours, e-mail and grants</td>
</tr>
</table>

## In your pocket

<img src="docs/images/en/phones.webp" alt="Quanta on the phone: home, chat, bookings and a page in dark mode">

The Android app writes even far from the lab's computer and sends everything when it comes back.

## Download

| | File | |
|---|---|---|
| **Windows** 10/11 | `Quanta-…-setup.exe` | [How to install](docs/install.md#windows) |
| **Linux** | `Quanta-…-x86_64.AppImage`, `.deb` or `.rpm` | [How to install](docs/install.md#linux) |
| **Android** 10+ | `Quanta-….apk` | [How to install](docs/install.md#android) |
| **Server** (optional) | Docker | [How to install](docs/install.md#server-with-docker) |

All of them are in **[Releases](../../releases/latest)**. Start with the computer app: it works alone, and it can become the lab's hub later.

## Good to know

- The installers are not signed with a paid certificate, so Windows and Android ask for confirmation. The [guide](docs/install.md) shows what to click.
- There is no macOS or iOS app yet. With a server, both can use Quanta in the browser.
- Away from the hub only the notebook works; chat, bookings and stock wait for it.
- Keep backups. Quanta makes one a day by itself, on the same computer: copy it somewhere else from time to time.

Found a problem or have an idea? [Tell us](../../issues/new/choose). Want to help build it? [Everyone is welcome](CONTRIBUTING.md).

## For developers

Python (FastAPI, SQLAlchemy), React with TypeScript, Tauri and a little Rust. See the [developer guide](docs/development.md) and [how to contribute](CONTRIBUTING.md).

## Cite

If Quanta helped your research, use **Cite this repository**, on the right side of this page.

## License

[AGPL-3.0](LICENSE): use it, study it, change it and share it. If you offer a changed version to others, also over a network, share the changes under the same license.
