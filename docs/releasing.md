# Releasing

Samson runs these scripts, on a Mac, on a clean and up-to-date `main`. Each shows the new changelog section and asks before it changes
anything.

## The program (Core)

```bash
uv run python tools/release.py major --dry-run    # look first; changes nothing
uv run python tools/release.py major              # 0.1.0 -> 1.0.0; later `minor`, or nothing for a patch
```

It writes the version, the lock files and `CHANGELOG.md`, commits "Release X.Y.Z" and pushes `main`. `claude -p` summarizes the commits; `--no-ai`
uses the plain list.

## The console

After Core, because the zips contain Core:

```bash
uv run --directory console python tools/release.py major --dry-run
uv run --directory console python tools/release.py major
```

It builds the zip for Windows and the signed Mac app, which Apple checks first (a few minutes), commits "Console release X.Y.Z", pushes, and
makes the GitHub release `console-vX.Y.Z` with both zips. This is what people download.

It needs on that Mac:

- the certificate "Developer ID Application" in the keychain,
- the notary login, saved once as `careactive-notary`:
  `xcrun notarytool store-credentials careactive-notary` (it asks for everything; nothing is stored in the repository),
- the GitHub program `gh`, logged in.

`--build-only` makes the zips in `console/dist/` without releasing.

## The website

`site/` is published by `.github/workflows/pages.yml` at every push to `main` that changes it. Once, in the repository on GitHub:
**Settings > Pages > Source: GitHub Actions**.

Look at it first with `python3 -m http.server -d site 8080`. Take new pictures after changing a page that is in them:

```bash
uv run --directory console --with playwright --with pillow tools/site_pictures.py
```
