# Security

[Português](#em-português)

## Reporting a problem

**Please don't open a public issue.** Use **[Report a vulnerability](https://github.com/Mey3rnery/quanta/security/advisories/new)**, which only the maintainer can read. Say which version and system you use, how to repeat the problem, and what someone could do with it. Don't send real research data.

Quanta is maintained by one person. You will get an answer as soon as possible, and the fix will be announced in the release notes.

## Versions

Only the [latest version](https://github.com/Mey3rnery/quanta/releases/latest) gets fixes.

## What Quanta protects, and what it doesn't

- Between the lab's computer (the hub) and the other devices, the connection is encrypted.
- Account passwords are stored as Argon2 hashes. Passwords of connected e-mail accounts and calendars are encrypted with a key kept in the data folder.
- Notebook revisions are chained by SHA-256, so a change made directly in the database can be detected.
- **The database, the attachments and the backups are not encrypted on disk**, and a backup also carries the key of the stored passwords. Whoever can open the hub's files can read them: protect that computer, and turn on disk encryption if the data calls for it.
- The installers have no paid signature. Each release brings `SHA256SUMS.txt`, to check the files you downloaded.

## Em português

**Não abra uma issue pública** para falhas de segurança. Use **[Report a vulnerability](https://github.com/Mey3rnery/quanta/security/advisories/new)**: só o responsável pelo projeto lê. Conte a versão, o sistema, como repetir o problema e o que alguém poderia fazer com ele, sem enviar dados reais de pesquisa. Só a versão mais recente recebe correções.

**O banco de dados, os anexos e as cópias de segurança não são criptografados no disco**, e cada cópia leva também a chave das senhas guardadas. Quem abre os arquivos do hub consegue ler: proteja esse computador e, se os dados pedirem, ligue a criptografia do disco.
