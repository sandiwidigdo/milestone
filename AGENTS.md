# AGENTS.md — Milestone (rules for coding agents)
1. Read `docs/STATUS.md` first. Code, comments and docs in English; user-facing text is Indonesian (the source language).
2. Every change on its own branch and pull request; `.venv/bin/python -m pytest -q` must pass; review from your own test
   results before merging.
3. Never commit secrets or data (`MILESTONE_DATA`), never print passwords or tokens. Never delete data: flag deleted
   tasks, archive timelines, deactivate accounts.
4. The repository is public: no personal data, internal company information or real customer names in code, tests,
   docs, images or commit messages.
5. Installing packages or services on the maintainer's computer needs the maintainer's yes.
