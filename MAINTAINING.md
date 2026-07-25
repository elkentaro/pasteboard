# Maintaining PasteBox

## First GitHub Publish

Create an empty GitHub repository first. Do not initialize it with a README, license, or `.gitignore`; this checkout already contains those files.

If this checkout has any existing remote that does not point to your PasteBox repository, replace it before pushing:

```bash
git remote -v
git remote remove origin
git remote add origin git@github.com:YOUR_ACCOUNT/pastebox.git
```

PasteBox should start as its own repository history. Create a root commit for the current project state:

```bash
git switch --orphan main
git rm --cached -r .
git add .
git commit -m "Initial PasteBox repository"
git push -u origin main
```

If `git switch --orphan main` reports that `main` already exists, use another temporary orphan branch and rename it after the commit:

```bash
git switch --orphan pastebox-root
git rm --cached -r .
git add .
git commit -m "Initial PasteBox repository"
git branch -M main
git push -u origin main
```

## Routine Maintenance

Before committing:

```bash
make test
git diff --check
git status --short
```

Before changing configuration defaults, confirm `pastebox.cfg.example`, `README.md`, and any tests still agree.

## Releases

Update `CHANGELOG.md`, run checks, then tag:

```bash
git status --short
make test
git tag v0.1.0
git push origin main --tags
```

Keep `pastebox.cfg`, `.venv/`, generated systemd units, and `data/` out of commits.
