<p align="center">
  <img src="./rota/web/static/logo.svg" alt="Rota logo" width="84" height="84" />
</p>

<h1 align="center">Rota</h1>

<p align="center">
  From request to UAT: a thin layer that hands the work agents prepare to the right human, together with the evidence.
</p>

<p align="center">
  <a href="./README.md">Türkçe</a> · <b>English</b>
</p>

<p align="center">
  <a href="https://github.com/halilugur/rota/actions/workflows/ci.yml"><img src="https://github.com/halilugur/rota/actions/workflows/ci.yml/badge.svg" alt="CI" /></a>
  <a href="./LICENSE"><img src="https://img.shields.io/badge/License-Apache--2.0-f0907c.svg" alt="License: Apache-2.0" /></a>
  <img src="https://img.shields.io/badge/Python-3.12%2B-1d1613.svg" alt="Python 3.12+" />
  <img src="https://img.shields.io/badge/PostgreSQL-17-1d1613.svg" alt="PostgreSQL 17" />
</p>

---

Rota walks a request all the way to a UAT release with AI agents, and at every step hands responsibility to the right human. It runs on top of the issue, docs and code tools a company already uses and does not replace them: the state of a piece of work lives in the tool's own record, not in Rota's database.

> **A note on language.** Rota was built for Turkish-speaking teams. The interface, the agent prompts, the code identifiers and most file names are in Turkish; this page keeps the original names in `code` and explains them in English. Rota means "route".

<p align="center">
  <img src="./docs/img/sirada.png" alt="The queue screen: an open-question card in front of an analyst" width="860" />
</p>

## Contents

- [How it works](#how-it-works)
- [Highlights](#highlights)
- [Screens](#screens)
- [Quick start](#quick-start)
- [Supported tools](#supported-tools)
- [Sign-in (OIDC)](#sign-in-oidc)
- [Model provider](#model-provider)
- [Settings](#settings)
- [Layout](#layout)
- [Tests](#tests)
- [Status](#status)
- [License](#license)

## How it works

```mermaid
flowchart TB
    subgraph prepare["Request and spec"]
        direction LR
        T["Request<br/><i>product group</i>"] --> S["Spec<br/><i>spec agent</i>"]
        S --> SO["Spec approval<br/><i>analyst group</i>"]
        SO -. sends back .-> T
    end
    subgraph deliver["Code and delivery"]
        direction LR
        K["Code<br/><i>code agent</i>"] --> TE["Tests<br/><i>test agent</i>"]
        TE --> KO["Code approval<br/><i>engineer group</i>"]
        KO --> R["UAT release<br/><i>tech lead group</i>"]
        R --> U["UAT testing<br/><i>test group</i>"]
        KO -. sends back .-> K
        U -. reports a defect .-> K
    end
    prepare -- approved spec --> deliver
```

1. A product owner picks a project and shapes the request by talking to an agent. Until it is saved, the conversation is visible only to them.
2. On save, a record is opened in the issue tool and the spec agent writes the spec. Whatever it cannot know, it asks the analyst as open questions.
3. The analyst answers the questions and approves the spec, or sends it back to the requester with a reason.
4. The code agent writes the code, then a separate test agent writes the tests. If the tests pass, a change request is opened with the evidence attached.
5. An engineer approves (the change is merged with their own permission), sends it back, or takes the work over.
6. The tech lead cuts a UAT release; the test group approves UAT or sends the defect back to the agent.

If the agent cannot finish a piece of work in three attempts, or a defect persists after three UAT rounds, the work goes to an engineer. If the agent cannot start a step at all, the work is flagged as "agent could not be run" and lands on the project manager's desk.

## Highlights

- **Humans decide, with the evidence next to them.** Every step arrives in front of the responsible group as a decision card: what was prepared, which tests passed, how many tokens were spent, what happens next.
- **Agents cannot approve.** Approving, sending back and merging happen with the person's own access token and permission. One person cannot complete every human step of the same piece of work alone.
- **Evidence is output, not a claim.** Tests are run by the runner, not by the agent; the result is written to the commit status and the change request. If the test agent touches production code, its change is reverted.
- **Your tools stay where they are.** Issues, docs and code are three independent providers; Gitea, GitLab and Atlassian Data Center are supported, and mixed setups work.
- **State lives in the tool.** The step, the attempts and the evidence are kept in the issue tool's record. If someone edits the record by hand in the tool, their change wins.
- **Team rules.** Rules written by the project manager are given to the spec and code agents as instructions, and the card shows which rules were applied.
- **Model-agnostic.** Works with any provider that speaks Anthropic's message format; the core does not care which model runs inside the agent container.
- **Enterprise sign-in.** OpenID Connect (Keycloak or any provider that serves a discovery document), with a Keycloak login theme in Rota's look.
- **Append-only audit log.** Audit rows can only be added; updates and deletes are blocked in the database.

## Screens

| Work list | Work page |
| --- | --- |
| ![Work list: filters, step, owner, waiting time and spend](./docs/img/isler.png) | ![Work page: the stops of the work and the agent's last run](./docs/img/is.png) |

- **Sırada (Queue):** the work waiting for your approval, as decision cards.
- **İşler (Work):** every piece of work in the project, with its step, owner, waiting time and token spend.
- **Talep (Request):** where a request is shaped in conversation with the agent.
- **Ekip (Team):** approval groups, codebases, model selection and team rules.

## Quick start

You need Docker, Python 3.12 or later, [`uv`](https://docs.astral.sh/uv/), and the address and key of an Anthropic-compatible model provider.

```bash
git clone https://github.com/halilugur/rota.git && cd rota

scripts/dev_up.sh                               # PostgreSQL and Gitea
uv venv --python 3.13 .venv
uv pip install --python .venv/bin/python -e ".[dev]"
cp .env.example .env                            # configure the model provider here
docker build -t rota-runner:dev runner          # agent job image
.venv/bin/python scripts/dev_setup.py           # people, sample project, groups

.venv/bin/python -m rota.worker                 # worker (in a separate terminal)
.venv/bin/uvicorn rota.web.app:app --port 4180  # UI: http://localhost:4180
```

In development mode (`ROTA_AUTH=dev`) the person you act as is chosen from the list at the top right. Sample people: Ayşe and Selin (product), Deniz and Burak (analyst), Zeynep and Can (engineer), Mert (tech lead and project manager), Gül (test).

The setup scripts generate local passwords and access tokens themselves and keep them under `.dev/`, which is not committed.

## Supported tools

Rota's core does not know any product by name. All communication with tools goes through the adapters under `rota/adapters/`; the contract is in `rota/adapters/base.py`. Issues, docs and code are **three independent providers**, each chosen separately:

| Setting | Role | Values |
| --- | --- | --- |
| `ROTA_ISSUE_PROVIDER` | Issues | `gitea`, `gitlab`, `jira-dc` |
| `ROTA_DOCS_PROVIDER` | Spec documents | `gitea`, `gitlab`, `confluence-dc` |
| `ROTA_CODE_PROVIDER` | Codebase | `gitea`, `gitlab`, `bitbucket-dc` |

All three can be the same product or different ones. Each person defines their own personal access token per provider on the Account screen. If a project has a different name in the docs or code provider, it is mapped in the `proje_esleme` table.

| Concept in Rota | Gitea | GitLab | Atlassian Data Center |
| --- | --- | --- | --- |
| Project | organization | top-level group | Jira project |
| Issues | `talepler` repository | `talepler` project | Jira |
| State of the work | a single comment owned by Rota | one comment per author | hidden issue properties |
| Spec documents | `talepler/belgeler` | `talepler/belgeler` | Confluence page |
| Codebase | the organization's repositories | the group's projects | Bitbucket repository |
| Change request | pull request | merge request | pull request |
| Test status | commit status | commit status | build status |
| UAT release | release | release | tag (Bitbucket has no releases) |

In every provider the team and the `rota-ajan` user have write access to the project; in code repositories the main branch is protected and changes are merged only through a change request.

Known limits: in GitLab, subgroups do not count as projects. Jira Data Center descriptions do not render Markdown, so the body Rota writes shows as plain text. There are no adapters for Atlassian Cloud or GitHub.

To try them locally there are `scripts/dev_setup_gitlab.py` and `scripts/dev_setup_atlassian.py jira|bitbucket|confluence`. The Atlassian script uses the three-hour trial licenses Atlassian publishes for developers; the three products together need about 6.5 GB of memory.

### Preparing a codebase for Rota

Add `.rota/proje.toml` at the root of the codebase (`kurulum` is the setup command, `harita.ozet` a short map of the code):

```toml
kurulum = "pip install -q -e . pytest"
test = "python -m pytest -q"

[harita]
ozet = "Where the code lives and how it is tested, in a sentence or two."
```

Without a test command, the agent does not work in that codebase.

## Sign-in (OIDC)

In development the person is chosen from a list (`ROTA_AUTH=dev`); this mode must not be left on in production. A deployment uses OpenID Connect with `ROTA_AUTH=oidc`: authorization code flow, PKCE (`S256`), an ID token whose signature and audience are verified, an optional role requirement, and a sign-out that also ends the provider session.

What to set up at the provider (in Keycloak's terms):

1. An OpenID Connect client named `rota`: standard flow on, client authentication on (confidential client), PKCE method `S256`.
2. Valid redirect URI `https://<rota address>/giris/don`, post-logout redirect URI `https://<rota address>/cikildi`.
3. Optional: a role or group such as `rota-kullanici`. If `ROTA_OIDC_ROLE` is set, only people who have it can sign in.

The person's identity is read from `preferred_username` and must match their username in the issue tool. On first sign-in the person is registered and asked to define their tool access tokens. Approval groups are managed on the Team screen; they are not mapped from the provider.

`deploy/keycloak/themes/rota` is a Keycloak login theme in Rota's look (sign-in, error and sign-out confirmation pages, Turkish texts). Copy it under `themes/` in your Keycloak and select it as the login theme in the realm settings.

To try it locally:

```bash
ROTA_KEYCLOAK_ADMIN=<password> docker-compose --profile kimlik up -d keycloak
```

The realm, the client and the test users are loaded from `deploy/keycloak/rota-realm.json`. The client secret (`rota-yerel-gelistirme-gizlisi`) and the user passwords in that file are **for local development only** and must not be used in a real deployment.

## Model provider

Rota works with any provider that speaks Anthropic's message format. The configuration is three fields: address, model name, key.

```
ROTA_MODEL_NAME=<model name>
ROTA_MODEL_BASE_URL=https://<provider address>
ROTA_MODEL_TOKEN=<key>
```

The address and key can also be read from a Claude Code settings file (`ROTA_PROVIDER_SETTINGS=/path/settings.json`), so the key never has to be written into project files. Models are listed live from the provider; the project manager sets the default per role on the Team screen.

The dollar amount on the screens is an estimate computed from the provider's list price, not an invoice. Prices can be overridden with `ROTA_MODEL_PRICES`.

## Settings

Settings are given as environment variables or in a `.env` file at the root. The full list is in `.env.example`.

| Variable | Purpose |
| --- | --- |
| `ROTA_DB` | PostgreSQL connection URL |
| `ROTA_ISSUE_PROVIDER`, `ROTA_DOCS_PROVIDER`, `ROTA_CODE_PROVIDER` | Issue, docs and code providers |
| `ROTA_GITEA_URL`, `ROTA_GITLAB_URL`, `ROTA_JIRA_URL`, `ROTA_CONFLUENCE_URL`, `ROTA_BITBUCKET_URL` | Tool addresses |
| `ROTA_*_INTERNAL_URL` | The address the agent container uses, if it differs |
| `ROTA_MODEL_NAME`, `ROTA_MODEL_BASE_URL`, `ROTA_MODEL_TOKEN` | Model provider |
| `ROTA_PROVIDER_SETTINGS` | Claude Code settings file to read the address and key from |
| `ROTA_MODEL_PRICES` | Model prices: `{"model": [input, output]}`, dollars per million tokens |
| `ROTA_AUTH` | `dev` or `oidc` |
| `ROTA_OIDC_ISSUER`, `ROTA_OIDC_CLIENT_ID`, `ROTA_OIDC_CLIENT_SECRET` | OIDC provider and client |
| `ROTA_OIDC_ROLE`, `ROTA_OIDC_USER_CLAIM`, `ROTA_OIDC_NAME` | Role requirement, identity claim, name on the sign-in button |
| `ROTA_PUBLIC_URL` | Rota's externally visible address |
| `ROTA_SECRET` | Key that signs the session cookie; at least 32 characters in `oidc` mode |
| `ROTA_RUNNER_IMAGE`, `ROTA_RUNNER_NETWORK` | Agent job image and Docker network |
| `ROTA_MAX_TURNS` | Maximum number of turns an agent may take in one job |
| `ROTA_NOTIFY_WEBHOOK` | Address notified when work moves to a group |

## Layout

| File | Purpose |
| --- | --- |
| `rota/flow.py` | Steps, transitions, permission rules and decision cards |
| `rota/talks.py` | The request conversation and saving it |
| `rota/isler.py` | Queued jobs: writing the spec, running agents, maintenance |
| `rota/queue.py` | Job queue and scheduler on PostgreSQL |
| `rota/worker.py` | Worker: takes jobs from the queue and runs them |
| `rota/launcher.py` | Starts an agent job as a container |
| `rota/llm.py` | Model calls and spend tracking |
| `rota/auth.py` | Sign-in: development mode and OpenID Connect |
| `rota/kurallar.py` | Team rules |
| `rota/adapters/` | Adapters: Gitea, GitLab, Jira, Confluence, Bitbucket |
| `rota/web/` | UI (FastAPI and Jinja): Queue, Work, Request, Team, Account |
| `rota/migrations/` | Database migrations |
| `runner/` | Agent job container (Claude Agent SDK) |
| `deploy/` | OpenShift deployment drafts and the Keycloak theme |
| `scripts/` | Local setup and end-to-end trial scripts |

**What lives in PostgreSQL:** the job queue, request conversations, groups and memberships, codebase flags, team rules, token spend and the audit log. The state of the work does not live here.

**Agent job contract.** The executor does not know which model runs inside the container:

- Input: JSON in the `ROTA_TASK` environment variable (role, record, title, spec, note, rules, codebase address, branch).
- Output: commits pushed to the branch, `ROTA_STEP {json}` lines on stdout for progress, and a single final `ROTA_RESULT {json}` line.

## Tests

```bash
.venv/bin/python -m pytest -q
```

The tests run against a real PostgreSQL (`scripts/dev_up.sh`) and use their own database (`rota_test`); they do not touch development data. An in-memory fake stands in for the issue tool. The adapter tests against real products (`tests/test_gitea.py`, `test_gitlab.py`, `test_jira_dc.py`, `test_confluence_dc.py`, `test_bitbucket_dc.py`) are skipped when the product is not running.

End-to-end trial with a real model and a real tool: `.venv/bin/python scripts/uctan_uca.py`.

## Status

Rota is an early-stage project. It has been exercised end to end locally with a real model and real tools; it has not been run in production at a company. What works, what is untested and what is not written is spelled out in [`DURUM.md`](./DURUM.md) (in Turkish). The main gaps:

- No adapters for Atlassian Cloud or GitHub.
- Starting agent Jobs on OpenShift is not written; the launcher currently uses `docker run`.
- Tool access tokens are stored unencrypted in the database.
- No token limit is enforced; spend is only recorded.

## License

[Apache-2.0](./LICENSE)
