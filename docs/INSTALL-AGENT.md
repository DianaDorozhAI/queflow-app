# Install QueviFlow with an AI agent

[Русский](INSTALL-AGENT.ru.md)

Copy this request into an AI agent that can run commands on your computer.

> Install and open the latest stable QueviFlow desktop release on this computer. Follow https://github.com/DianaDorozhAI/queviflow-app/blob/main/docs/INSTALL-AGENT.md. Report the installed version, location, and launch result.

For a server setup, ask for installation with Docker Compose.

## Instructions for the agent

1. Identify the target computer, operating system, CPU architecture, and available disk space. Follow the user's requested version, drive, and install directory. If you only have a remote or isolated environment, state which step requires access to the user's machine.
2. Use the assets attached to the [latest stable GitHub release](https://github.com/DianaDorozhAI/queviflow-app/releases/latest), or the release the user named. Compare the selected file's SHA-256 with its entry in the release's `SHA256SUMS.txt` before running or extracting it. Use `Get-FileHash -Algorithm SHA256` on Windows, `shasum -a 256` on macOS, or `sha256sum` on Linux. Stop if the hashes differ.
3. Use the desktop installer for a personal desktop setup. Use the server archive for Docker Compose or for external REST and MCP clients.

### Desktop

- **Windows x64.** Run the release's `QueviFlow-<version>-win-x64.exe` in the user's session. Select the requested directory in the installer. For a scripted install in the default directory, run the verified installer with `/S` and check that it exits with code 0. Launch **QueviFlow** from the Start menu or desktop shortcut.
- **macOS 13 or later.** Use `QueviFlow-<version>-mac-arm64.dmg` for Apple Silicon or `QueviFlow-<version>-mac-x64.dmg` for Intel. Mount the image, copy `QueviFlow.app` into Applications, eject the image, and open the installed app.
- If the operating system requires user approval to install or launch, let the user respond to the prompt. See the signing details in the [desktop installation guide](INSTALL.md#desktop-app).

Verify that QueviFlow opens to sign-in or an existing workspace. Leave workspace creation to the user unless they request it. During an update, quit QueviFlow before installing over the existing copy and preserve the user's profile and files.

### Server with Docker Compose

1. Check that Docker is running and the Compose plugin is available. Download and verify the release's `QueviFlow-<version>.zip` asset and extract it into the requested directory.
2. From that directory, copy `.env.example` to `.env` if needed. Preserve an existing `.env`, the database volume, and uploaded files when updating. Run `docker compose up -d --build`.
3. Check `docker compose ps` and confirm that `http://127.0.0.1:8000/health` and `http://127.0.0.1:5173` respond on the target computer. If startup fails, inspect `docker compose logs api web`. [Server installation guide](INSTALL.md#with-docker)

Report the version, installation path, and verification result. If blocked, name the step that remains. A model provider and API key are only needed for optional AI features.
