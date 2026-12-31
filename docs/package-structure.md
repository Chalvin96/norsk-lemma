# Package structure

The console entry point is `lexicon = norsk_lexicon.cli.main:main`. Run it with
`uv run lexicon <command>`.

```text
src/norsk_lexicon/
├── domain/
│   ├── source/           Norwegian source models and interpretation
│   ├── english/          Occurrences, decisions, freshness and validation
│   └── panel/            Roles, packets, policy and judge rules
├── application/operations/
│   ├── generate.py       Assemble and execute a generation use case
│   ├── export/           Build, faithful export and editorial projection
│   └── enrichment/       Frequency, pronunciation and audio operations
├── workflow/             Panel orchestration, replay, concurrency and control
├── clients/
│   ├── llm/
│   │   ├── base.py       Harness protocol, replies and optional usage hook
│   │   ├── registry.py   Fixed transport dict and reasoning validation
│   │   ├── pi/           transport.py, events.py and openrouter.py
│   │   ├── opencode/     transport.py and events.py
│   │   └── claude/       transport.py and events.py
│   ├── ordbokene/        Source downloads
│   └── tts/              Google speech client
├── formats/              JSON serialization, schemas and repository root
├── resources/            Packaged runtime schemas, policy tables and default roles.json
├── workspace/            Filesystem defaults, atomic writes, store and journal files
└── cli/commands/         Argument parsing and command dispatch

tests/                    Mirrors production responsibilities; shared testdata/
scripts/                  Release, wheel smoke-test, README sync and public mirror helpers
```

Python modules have at most 800 lines, and functions have fewer than 50 lines.

The static import graph has these edges; arrows mean "imports." It has no cycles.
The architecture test checks acyclicity and the domain boundary.

```mermaid
graph TD
  cli --> application
  cli --> clients
  cli --> domain
  cli --> workspace
  cli --> formats
  application --> workflow
  application --> clients
  application --> domain
  application --> workspace
  application --> formats
  workflow --> clients
  workflow --> domain
  workflow --> workspace
  workflow --> formats
  clients --> domain
  clients --> formats
  clients --> workspace
  workspace --> domain
  workspace --> formats
  domain --> formats
  domain --> resources
```

`domain` imports no application, workflow, client or CLI code. Workflow imports
only `clients.llm.base` from the clients layer. Concrete harness selection belongs
to application assembly and CLI settings validation.

## Boundaries

- **Single responsibility:** source interpretation and panel policy live in the
  domain; workflow coordinates calls; workspace persists bytes; clients talk to
  external systems; CLI modules parse and dispatch commands. Export assembly and
  generation setup belong to application operations.
- **Open/closed:** a harness implements the contract in its own client subfolder
  and adds one registry entry. Workflow and panel policy need no provider branch.
- **Liskov substitution:** the same harness contract suite runs against every
  harness and a scripted harness, covering reply shape, error semantics and
  optional usage refresh.
- **Interface segregation:** ordinary transports implement `Harness`. Billing
  refresh uses an optional `refresh_usage` method with a default no-op.
- **Dependency inversion:** workflow uses the harness protocol and optional hook.
  Only pi owns OpenRouter lookup and the structured-output `oneOf` to `anyOf`
  transformation. Replay has no pi or OpenRouter imports.

## Ownership

Every command registers its parser through `add_parser`, with a help description;
`cli/main.py` parses and dispatches once. Export registers `run_export` directly
from `application/operations/export/run.py`. `export_fixtures` is a test helper in
`tests/application/operations/export/fixtures.py`.

`workspace/settings.py` owns filesystem and worker defaults used by the CLI,
clients and operations. `formats/paths.py` defines the single `K_REPO_ROOT`, so
domain policy readers can locate resources without importing persistence.

`workflow/replay.py` owns panel request assembly, replies, locks, retries and
replay. Panel prompts and label policy live in `domain/panel/policy.py`; judge
context lives in `judge.py`; translation selection lives in `domain/english/view.py`.
Each transport owns its argv and isolation settings. Shared event loading,
authentication selection, system prompt and agent-directory default live in
`clients/llm/base.py`. Only pi owns OpenRouter billing. Malformed authentication
raises a safe `TranslatorError`; a billing failure keeps the paid reply.
