# Contributing to Quanta

[Português](#em-português)

Thank you for helping. You don't need to write code: telling us what broke, or what your lab needs, already helps a lot.

## Problems and ideas

[Open an issue](https://github.com/Mey3rnery/quanta/issues/new/choose) and pick a form, in English or Portuguese. Don't attach real research data, passwords or connection codes. For a security problem, follow [SECURITY.md](SECURITY.md) instead.

## Code

1. For anything bigger than a small fix, open an issue first, so nobody works on something that won't fit.
2. Set up your computer with the [developer guide](docs/development.md).
3. Before sending a pull request, run:

   ```bash
   uv run pytest
   cd frontend && npx tsc -b && npm run build
   ```

What we keep to:

- **Simple screens.** Quanta is used by people who don't program. A new screen goes inside an existing area of the menu.
- **Two languages.** Every text of the interface goes into `frontend/src/locales/en.ts` **and** `pt-BR.ts`.
- **Notebook revisions are never edited or deleted.** They are chained by hash.
- **Nothing private leaks.** Whatever touches a page goes through `notebook/access.py`, and has a test.
- **Compatible licenses.** New libraries must be compatible with the AGPL-3.0 and work on Windows, Linux and macOS.
- A fix comes with a test that fails without it.

Every pull request is read and tested before it is accepted. When it is, it goes in under your name, and you appear among the project's contributors.

By contributing, you agree that your work is released under the [AGPL-3.0](LICENSE).

## Em português

Obrigado por ajudar! Não precisa programar: contar o que deu errado, ou o que falta no seu laboratório, já ajuda muito.

- **Problemas e ideias:** [abra uma issue](https://github.com/Mey3rnery/quanta/issues/new/choose) e escolha um formulário. Pode ser em português. Não envie dados reais de pesquisa, senhas nem códigos de conexão. Para falhas de segurança, siga o [SECURITY.md](SECURITY.md).
- **Código:** antes de uma mudança grande, abra uma issue para combinarmos. O [guia para quem programa](docs/desenvolvimento.md) mostra como rodar e testar. As regras são as da lista acima. Toda mudança é lida e testada antes de entrar; quando entra, vai com o seu nome, e você aparece entre os contribuidores do projeto.
