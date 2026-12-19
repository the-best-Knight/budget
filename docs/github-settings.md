# GitHub settings for this repo

Run these from a Mac signed in with `gh` as the repo owner. Each one changes a setting on GitHub,
so read it first. Check commands follow each one.

## Dependabot security alerts and fixes

```bash
gh api -X PUT repos/the-best-Knight/budget/vulnerability-alerts
gh api -X PUT repos/the-best-Knight/budget/automated-security-fixes
```

Check: `gh api repos/the-best-Knight/budget/vulnerability-alerts -i | head -1` should say `204`.

## Private vulnerability reporting

Lets someone report a security problem privately instead of in a public issue. SECURITY.md points there.

```bash
gh api -X PUT repos/the-best-Knight/budget/private-vulnerability-reporting
```

Check: `gh api repos/the-best-Knight/budget/private-vulnerability-reporting -q .enabled` should print `true`.

## A ruleset for main

Blocks force-pushes and deleting `main`, sends every change through a pull request, and needs
the tests, both CodeQL scans and the secret scan to pass first. No approvals needed, since one
person runs this repo.

```bash
gh api -X POST repos/the-best-Knight/budget/rulesets --input docs/main-ruleset.json
```

Check: `gh api repos/the-best-Knight/budget/rulesets -q '.[].name'` should list `main`.
