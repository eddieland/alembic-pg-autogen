# AGENTS.md

Instructions for any agent that works in this repository.

alembic-pg-autogen is a published Alembic extension. It adds PostgreSQL functions, views, triggers, grants, and
expressions to autogenerate. `README.md` describes what it manages, and what it does not.

Always use the Context7 MCP server for library or API documentation, code generation, and setup or configuration steps.
The user does not have to ask for it.

## Commands

```sh
make install    # uv sync --all-extras
make lint       # Format and fix files in place, then check spelling (codespell) and types (pyrefly).
make test-unit  # Unit tests. No Docker.
make test       # All tests. The integration tests need Docker.
make docs       # HTML documentation. A warning fails the build, as on Read the Docs.
make build      # The wheel and the sdist.

uv run pytest tests/alembic_pg_autogen/test_diff.py          # One file.
uv run pytest tests/alembic_pg_autogen/test_diff.py -k drop  # Some tests of one file.
uv run pytest --pg-version 15                                # Another PostgreSQL major version. The default is 18.
```

- Set `ALEMBIC_PG_AUTOGEN_TEST_URL` to run the integration tests on an existing server, without Docker. The form is
  `postgresql+psycopg://user:pw@host/db`. The PostGIS tests always need Docker.
- The squash tests skip when `pg_dump` is not on `PATH`. CI sets `ALEMBIC_PG_AUTOGEN_REQUIRE_PG_DUMP=1`, so they fail
  there.
- CI runs the tests on Python 3.10 to 3.14, and on PostgreSQL 14 to 18. Write code that Python 3.10 accepts.

## How to work

- Work on a branch and open a pull request. Never push to `main`. One concern per pull request, kept small.
- Pull requests are squash-merged. The title, or the subject of a single commit, becomes the commit on `main`. Give both
  the same words. Write words that a person can read, with a conventional commit prefix.
- Before you open one, run `make lint` and `make test`. Say in it what changed, how you checked it, and what you could
  not check.
- Open it as a draft. A fresh reviewer reads the diff. This is an agent that did not write it. Settle its findings
  before the merge. Leave merging to Eddie unless he says otherwise.
- Record in the repository what a future session needs (a decision, a trap, a measurement). Nothing else is kept.
- Write the design for a larger change in the GitHub issue before you write the code. A larger change adds a feature or
  changes public behavior. State the problem, the approach, and the decisions that a reviewer can question. Put
  prototype results in the same issue. A small fix needs no design text.
- Link the issue from the pull request. Describe the behavior change in the pull request body and in `CHANGELOG.md`.
- This project keeps no specification files. The tests and the docstrings describe the behavior.

## Traps

- codespell reports problems and does not change files, because its dictionary does not know the vocabulary of this
  project. For example, it once changed `brin` to "bring" in the README. Add a correct word that codespell reports to
  `ignore-words-list` in `pyproject.toml`.
- brash changes a comment directly above a constant to a `#:` doc comment. To keep a plain `#` note, put a blank line
  below it.
- Silence a pyrefly finding on one line with `# pyrefly: ignore[<code>]`, which names the code.
- brash needs Python 3.12 or later. `make lint` fails in an environment with an older Python. In that case, run
  `UV_PYTHON=3.12 make install`.

## Code conventions

`make lint` enforces the format, the docstrings, the types, and explicit imports. Wildcard (`*`) imports are banned. It
does not check these conventions, or checks only a part of them:

- **Line length**: 120 characters for all files (code, Markdown, and others).
- **Module ordering**: Public API functions first, `_private` helpers after, generally in order of usefulness to someone
  reading the module. Do not use visual fences/separators (e.g. `# ---- Private helpers ----`) to demarcate sections.
- **Prefer `NamedTuple` over `dataclass`**: Use `typing.NamedTuple` for data containers wherever possible. They are much
  cheaper to construct than frozen dataclasses, and they are immutable by default.
- **Use `if TYPE_CHECKING:` guards**: Import types used only for annotations inside `if TYPE_CHECKING:` blocks to
  minimize runtime import cost.
- **Prefer `Final` and immutable collection types**: Use `Final` for module-level and instance constants. Annotate
  collections with immutable types (`Mapping` over `dict`, `Sequence` over `list`, `AbstractSet` over `set`) unless
  mutation is intended. brash does a part of this. It adds `Final` to module constants, and widens a parameter that a
  function only reads.

## Documentation Style

These rules apply to the prose you write. The scope covers documentation, `README.md`, docstrings, and code comments.
The scope also covers this file, issues, commit messages, and pull request titles and bodies. Older prose predates the
rules. Rewrite that prose to this style when you edit it.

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
- A release starts with a pull request that writes the release date (UTC) in place of `unreleased`. After it merges, run
  the Tag workflow (`.github/workflows/tag.yml`). The workflow stops and creates no tag if the top heading has no date,
  or names another version than the tag. Never create, move, or delete a `v*` tag by hand.
- After a release, the top section has a date. The next pull request with a change that a user can see adds a new
  `## X.Y.Z (unreleased)` section above it, with the next patch version. Never add an entry to the section of a released
  version. CI fails if the newest release still says `unreleased`, or if its section has an entry that the tag does not
  have.
