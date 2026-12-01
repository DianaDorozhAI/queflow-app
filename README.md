# Queflow

**English** · [Русский](README.ru.md)

A self-hosted workspace for delegating tasks to AI and reviewing the result. One agent drafts, a second reviews, and a person accepts the result or requests changes.

**[Open the website](https://dianadorozhai.github.io/queflow-app/)** · **[Download Queflow](https://github.com/DianaDorozhAI/queflow-app/releases/latest)** · [Install locally](#install-locally) · [Product case study](docs/CASE-STUDY.md)

![Build and tests](https://github.com/DianaDorozhAI/queflow-app/actions/workflows/checks.yml/badge.svg)

![Tasks view with fictional data](apps/web/public/landing/board.webp)

## What it includes

- Tasks grouped by status, priority matrix, road map, sprints, activity journal, and CRM.
- Model connections and reusable worker and reviewer profiles.
- Human approval and revision requests, with each attempt recorded on the task.
- REST and MCP for external agents. Russian and English interfaces.

## Install locally

Use Docker with the Compose plugin. Cloning the repository also requires Git. If you [download the release ZIP](https://github.com/DianaDorozhAI/queflow-app/releases/latest), extract it and start with the copy command.

```bash
git clone https://github.com/DianaDorozhAI/queflow-app.git
cd queflow-app
cp .env.example .env
docker compose up --build
```

In Windows PowerShell, use `Copy-Item .env.example .env` for the copy step. Open [localhost:5173](http://localhost:5173) and select **Create a workspace**.

You can manage tasks without a model key. See the [install guide](docs/INSTALL.md) for model setup, a first review, and a SQLite option without Docker. The GitHub Pages site is a public walkthrough. Installation runs the app and API on your machine.

## Documentation

- [Installation and development](docs/INSTALL.md)
- [Product case study](docs/CASE-STUDY.md)
- [Release notes and checksums](https://github.com/DianaDorozhAI/queflow-app/releases/latest)
- [Third-party notices](THIRD_PARTY_NOTICES.md)

Early release. Created by [Diana / DianaDorozhAI](https://github.com/DianaDorozhAI). [MIT License](LICENSE).
