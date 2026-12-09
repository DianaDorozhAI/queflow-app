# QueviFlow desktop builds

Use a native Windows x64, macOS Apple Silicon, or macOS Intel environment with Python 3.13 and Node.js 24.

```sh
python -m pip install -e apps/api -r apps/desktop/requirements-build.txt
npm ci --prefix apps/web
npm ci --prefix apps/desktop
npm run web --prefix apps/desktop
python apps/desktop/build_backend.py
```

For a macOS Intel build, install Homebrew’s 'openssl@3' and use this command for the first step so that the installed Cryptography extension includes its own OpenSSL.

~~~sh
OPENSSL_DIR="$(brew --prefix openssl@3)" OPENSSL_STATIC=1 \
  python -m pip install --no-cache-dir --no-binary cryptography \
  -e apps/api -r apps/desktop/requirements-build.txt
~~~

On Windows run `npm run dist --prefix apps/desktop -- --win --x64`. On macOS use `--mac --arm64` or `--mac --x64`, matching the host. Output goes to `apps/desktop/dist/installers`. The desktop workflow builds all three using native hosts and runs an installation and upgrade check against a temporary profile. The unpacked desktop can be launched for development with `npx --prefix apps/desktop electron apps/desktop` after building both resources.

Current Windows builds lack Authenticode. Current macOS builds use an ad-hoc signature for testing and lack Developer ID signing and notarization. Distribution signing requires a Windows signing certificate or signing service and, on macOS, a Developer ID Application certificate and Apple notarization credentials. Review the Electron Builder configuration before producing those builds.

The embedded backend uses the shared FastAPI app and a versioned SQLite schema. Keep `migrations/0001_initial.sql` as the original desktop schema and add a numbered migration to `MIGRATIONS` in `backend.py` for subsequent schema changes. The PostgreSQL Alembic migrations continue to govern the server.
