# OverBranch Self-Host Edition

Run OverBranch on your computer. LaTeX compiles in your browser.

## Start with one command

Open **Terminal** on macOS or Linux, or **PowerShell** on Windows. Copy the command for your system, paste it, and press **Enter**. You can do this without downloading the repository.

**Linux / macOS / WSL / Git Bash**
```bash
curl -fsSL https://raw.githubusercontent.com/abin-karukappallil/overbranch-selfhost/main/install.sh | bash
```

**Windows (PowerShell)**
```powershell
irm https://raw.githubusercontent.com/abin-karukappallil/overbranch-selfhost/main/install.ps1 | iex
```

When setup finishes, open **[localhost:3000](http://localhost:3000)** in Chrome or Edge. The first time you open a project, the browser downloads about 516 MiB of LaTeX tools. Let it finish before closing the tab.

The installer downloads the app and tries to install Docker if needed. If Docker Desktop asks you to restart or accept its terms, finish setup, open Docker Desktop, and run the same command again.

**Next time**, open a new terminal and type `overbranch` to start or `overbranch stop` to stop.

### Already cloned this repository and have Docker running?

From the repository folder, run

```bash
docker compose up -d
```

`docker-compose.yml` is pull-only: it never silently falls back to a local build.

## The `overbranch` command

| Command | Action |
| :-- | :-- |
| `overbranch` | Pull (if needed), start, open the browser |
| `overbranch stop` | Stop the containers (data is kept) |
| `overbranch restart` / `status` / `logs` | Restart / show state / follow logs |
| `overbranch update` | Pull the latest image and restart |
| `overbranch backup [file.tgz]` | Export your database and projects |
| `overbranch restore file.tgz` | Replace current data from a backup |
| `overbranch build` | Build the app image locally instead of pulling (needs `git`) |

`run.sh`, `run.bat`, `run.py`, `start.sh` and `docker-up.*` still work; they forward to the installers.

## Where your data lives

Two Docker named volumes, identical on every OS: `overbranch-data` (SQLite database) and `overbranch-uploads` (projects). They survive `stop`, `update` and image upgrades. Use `overbranch backup` to copy them to a host file. Upgrading from an older install that kept `overbranch.db` beside the compose file? The installer migrates it automatically.

## Building from source

| Goal | Command |
| :-- | :-- |
| Build from source with prepared runtime | `docker compose -f docker-compose.yml -f docker-compose.build.yml up -d --build` |

## What's in the image

- Browser pdfTeX handles compatible documents. Unkernel runs TeX Live for complex projects, XeLaTeX, LuaLaTeX and bibliography tools. Use current Chromium on localhost or trusted HTTPS. Allow about 516 MiB for Core and additional browser storage for project data.
- Keep the initiating tab open for AI and PDF import verification. TeX runs locally. Verification PDFs and logs go back to the selfhost API for comparison and repairs.
- The container runs Next.js on 3000, FastAPI on 8000 and Gemini Web2API on 8081.

For source builds, extract the runtime into `public/browser-tex/runtime/` or follow [the builder instructions](docker/browser-tex/README.md). To package the runtime for CI, run `tar -C public/browser-tex/runtime -czf runtime.tar.gz .` and configure repository variables `BROWSER_TEX_RUNTIME_URL` and `BROWSER_TEX_RUNTIME_SHA256` with its download URL and SHA-256 digest. The app workflow verifies and bundles this archive on both architectures.

CI builds amd64 and arm64 images, checks application health and the runtime catalog, and verifies that the application container has no installed pdfLaTeX or latexmk.

## Troubleshooting

- **"image is not publicly readable yet"**: the maintainer has not made the GHCR package public. Use `overbranch build` meanwhile.
- **"you appear to be offline"**: connect and retry; an already-pulled image starts offline with `overbranch up`.
- **Port in use**: `PORT=3100 overbranch` (also `BACKEND_PORT`, `WEB2API_PORT`).
- **Docker not reachable**: start Docker Desktop and wait for "Engine running".

## Repository layout

```
docker-compose.yml          pull-only default (GHCR image + named volumes)
docker-compose.build.yml    opt-in: build the app image locally
Dockerfile                  app image with static browser runtime
docker/browser-tex/         browser image builder and smoke tests
.github/workflows/          CI: multi-arch app images -> GHCR
install.sh / install.ps1    installer and `overbranch` CLI
entrypoint.sh               starts Web2API, FastAPI and Next.js
backend/ app/ components/   FastAPI engine and Next.js UI
```

## License

[MIT](LICENSE)
