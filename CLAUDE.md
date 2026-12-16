# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## Project Overview

alembic-pg-autogen is an early-stage Python package (currently placeholder). It uses **uv** as the package manager,
**hatchling** as the build backend, and **uv-dynamic-versioning** for git-tag-based versioning.

Always use Context7 MCP when I need library/API documentation, code generation, setup or configuration steps without me
having to explicitly ask.

## Commands

```bash
make install     # uv sync --all-extras
make lint        # Runs mdformat, brash, ruff check --fix, ruff format, codespell, basedpyright --stats
make test        # uv run pytest
make build       # uv build
make upgrade     # uv sync --upgrade --all-extras --dev
make clean       # Remove build artifacts, caches, .venv
```

Run a single test:

```bash
uv run pytest tests/test_placeholder.py
uv run pytest -k "test_name"
```

## Code Layout

- `src/alembic_pg_autogen/`: package source (src layout)
- `tests/`: pytest tests (pytest also discovers tests in `src/`)

## Code Style & Tooling

- **Line length**: 120 characters for all files (code, markdown, etc.).
- **Ruff**: Line length 120. Lints for errors, style, import ordering, modern Python idioms, bug-prone patterns,
  docstrings (Google convention), and logging format. **Wildcard (`*`) imports are banned**. Always use explicit
  imports. All public modules/functions/classes in `src/` require docstrings; tests are exempt.
- **BasedPyright**: Type checker. Configured in pyproject.toml with several strict rules relaxed (reportAny,
  reportUnusedCallResult, etc.).
- **mdformat**: Markdown formatter (wrap 120, LF line endings). Plugins: mdformat-gfm (GitHub Flavored Markdown),
  mdformat-pyproject (config from pyproject.toml), mdformat-ruff (formats Python code blocks). Runs on `make fmt` and as
  a prek hook.
- **Always run mdformat after changing any markdown file**: `README.md`, `CHANGELOG.md`, `CLAUDE.md`, and anything under
  `openspec/` or `docs/`. Run `make fmt` (or `uv run mdformat README.md CHANGELOG.md CLAUDE.md openspec/`) and confirm
  with `uv run mdformat --check README.md CHANGELOG.md CLAUDE.md openspec/`, which is what CI gates on: a bullet wrapped
  short of 120 characters is enough to fail the build. The `PostToolUse` hook in `.claude/settings.json` formats
  markdown automatically, but only for files written with the Edit/Write tools. Markdown written through the shell
  (heredocs, `sed`, scripts) bypasses the hook. Re-run the check after any late edit; ticking off a task list counts.
- **Codespell**: Spell checking on src, tests, docs, and markdown files. Codespell reports problems. It does not change
  files, because its dictionary does not know the vocabulary of this project. For example, it once changed `brin` to
  "bring" in the README. Add a correct word that codespell reports to `ignore-words-list` in `pyproject.toml`.
- **brash**: Codemods that change the code to match some conventions of this file. `final-constants` adds `Final` to
  each `UPPER_CASE` module constant. `doc-comments` changes a comment directly above a constant to a `#:` doc comment.
  To keep a plain `#` note, put a blank line below it. `general-params` changes a `list`, `dict`, or `set` parameter
  that a function only reads to a more general type. `empty-collections` adds a type to an empty collection that a
  function fills. `make fmt` runs brash before ruff. CI runs `brash --check` and shows the diff of each change that
  brash would make. `[tool.brash]` in `pyproject.toml` sets `target-version = "py310"`. brash needs Python 3.12 or
  later.
- `make fmt` runs mdformat, brash, and `ruff check --fix`. These tools change files in place, so `make lint` also
  changes files.
- **Module ordering**: Public API functions first, `_private` helpers after, generally in order of usefulness to someone
  reading the module. Do not use visual fences/separators (e.g. `# ---- Private helpers ----`) to demarcate sections.
- **Prefer `NamedTuple` over `dataclass`**: Use `typing.NamedTuple` for data containers wherever possible. They are much
  cheaper to construct than frozen dataclasses, and they are immutable by default.
- **Use `if TYPE_CHECKING:` guards**: Import types used only for annotations inside `if TYPE_CHECKING:` blocks to
  minimize runtime import cost.
- **Prefer `Final` and immutable collection types**: Use `Final` for module-level and instance constants. Annotate
  collections with immutable types (`Mapping` over `dict`, `Sequence` over `list`, `AbstractSet` over `set`) unless
  mutation is intended.

## Documentation Style

These rules apply to the prose you write. The scope covers documentation, `README.md`, docstrings, and code comments.
The scope also covers OpenSpec artifacts, commit messages, and pull request titles and bodies. OpenSpec artifacts
include proposals, design docs, specs, and task lists.

The rules apply to this file too. Older prose in this repository predates the rules. Rewrite that prose to this style
when you edit it.

The style follows the principles of ASD-STE100 (simplified technical English), applied informally. The rules below are
authoritative. Write for readers whose first language is not English.

Required:

- Write one idea per sentence. Keep each sentence under 20 words.
- Use active voice and present tense.
- Use the same term for the same concept every time.
- Use concrete nouns. Name the file, service, table, or function.

Not allowed:

- Dashes (em dash, en dash, or hyphen) as punctuation between clauses. Use a period, a comma, or parentheses instead.
- Idioms. Write the literal meaning. A non-native speaker may not recognize the idiom.
- Phrasal verbs. Write "start" instead of "spin up". Write "remove" instead of "tear down". Write "deploy" instead of
  "roll out". Write "use" instead of "fall back on".
- Evaluative adjectives: robust, elegant, seamless, comprehensive, powerful, significant, critical, clean.
- The patterns "not just X, but Y" and "it's not X, it's Y".
- Lists of three items written for rhythm instead of content.
- Openers that delay the point: "This ticket aims to", "In order to", "As part of our ongoing effort".

## Changelog

`CHANGELOG.md` lists the changes in each release. alembic-pg-autogen and postgast use the same format.

- Each released version has a section `## X.Y.Z (YYYY-MM-DD)`. The newest release is first.
- The top section is `## X.Y.Z (unreleased)`. `X.Y.Z` is the version of the next release.
- Add an entry to the top section for each change that a user of the package can see. Put the entry under `### Added`,
  `### Changed`, `### Fixed`, or `### Removed`. End the entry with a link to the issue or pull request.
- Start the entry for a change that can break existing code with `**Breaking:**`.
- Raise the version in the top heading when a change needs a larger release. Before 1.0, a new feature or a breaking
  change raises the minor version. A fix raises the patch version.
- Do not edit the sections of released versions. The exception is a fix to a mistake.
- The Tag workflow (`.github/workflows/tag.yml`) reads the version in the top heading before it creates the tag. If the
  tag has another version, the workflow stops and creates no tag. The heading can end in `(unreleased)` or a date.
- After the release, one pull request writes the release date in place of `unreleased`. The same pull request adds a new
  empty `## X.Y.Z (unreleased)` section with the next patch version.

## Python Version

Requires Python >=3.10, \<4.0. CI tests against 3.10–3.14.

## OpenSpec

This project uses **OpenSpec** for spec-driven changes. When implementing code, check for active changes in
`openspec/changes/`. These directories contain proposals, design docs, specs, and task lists that describe what to build
and how.

- `openspec/specs/`: main specification files (source of truth for the project's design)
- `openspec/changes/`: active changes with artifacts (proposal, design, delta specs, tasks)
- `openspec/changes/archive/`: completed changes
- `openspec/config.yaml`: OpenSpec configuration

When working on an OpenSpec change, read all context files (proposal, design, specs, tasks) before implementing. Keep
changes minimal and scoped to each task. Mark tasks complete (`- [ ]` → `- [x]`) as you finish them.
