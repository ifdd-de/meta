# Changelog

The version scheme follows the other IFDD repositories: `YY.MM.XY`, X is the
variant (0 development/demo, 1 first production variant, …), Y the attempt;
releases before 26.11.11 followed `YY.MM.N`.

## [26.12.14] - 2026-12-31

- Version aligned across all ifdd-de repositories (26.12.14); demo, examples and
  the update test (from v26.12.13) follow.
- **Breaking:** the description has one block per service with everything about
  it; the form before is not read any more. `compile` stops on it and lists
  every place to change, all at once. The generated files stay the same but
  for the images below. Set `templates.ref` to v26.12.14 in the same step: the
  new images need the templates of this release.

  | Before | Now |
  |---|---|
  | `services: [proxy, be]` | `services: {proxy: {}, be: {}}`, one per line |
  | no `services` (all but lab) | name them; `docs/examples/` has sets to copy |
  | `wf_git: external` | `services.wf.git: external` |
  | `templates.refs: {be: main}` | `services.be.ref: main` |
  | `overrides: {ifdd_be_max_workers: 8}` | `services.be.settings.max_workers: 8` |
  | `overrides: {ifdd_be_host: h}` | `services.be.host: h` |
  | `overrides: {ifdd_wf_docker_mode: [socket, dind]}` | `services.wf.settings.docker_mode: socket` |
  | `overrides` for a variable of no service here | unchanged |

- Descriptions to copy: `docs/examples/static`, `core`, `timeseries`, `full`.
- ts, wf and lab no longer need be: `compile` warns that they use it. A service
  with a host now needs the proxy.
- `create` makes only the instances that are missing; before, it stopped at the
  first existing one. It stops before it makes anything if an existing Keycloak
  has no client for a new service.
- `update` also finds instances made with other values than the description now
  has, without a new template release. It signs a new certificate from the
  present local CA for new host names (needs the template proxy 26.12.14),
  refuses another slug, network or prefix, and names services without an
  instance and instances without a service.
- `status` names removed services, `down --only` stops them and `down --purge`
  takes them along. `local-setup` replaces an outdated block in `/etc/hosts`.
- `build` fetches every upstream image again: the base images of be, ui and
  ts-api and the databases of be, wf and lab too. Before, a host kept those it
  had, without later security fixes of the same tag.
- Images in `defaults.yaml`: Keycloak 26.8.4 (needs the template keycloak
  26.12.14), Grafana 13.4.1, Traefik v3.8.3, Kestra v2.1.3, VictoriaMetrics
  v1.159.0, socket proxy 3.4, minimal-notebook 2026-12-28.
- cruft 2.17, typer 0.35, playwright 1.66.
- CI: no port 443 on 127.0.0.2, where a service of GitHub listens on some
  runners; the build is tried a second time after a failed download. The update
  test makes the older installation with the `ifdd-meta` of that release.
- `compile` names the place of a wrong value and the most similar variable.
- What the tool knows about a service stands in one entry of
  `data/services.yaml`; before, it was spread over 15 tables in three modules.
  The generated files stay the same. `keycloak secrets` prints its lines in
  the order of the services.

## [26.12.13] - 2026-12-31

- Version aligned across all ifdd-de repositories (26.12.13); demo, examples
  of the stages and the update test (from v26.12.12) follow.
- New variables in `defaults.yaml`: `ifdd_be_enable_otel` (default `n`) and
  `ifdd_be_otlp_endpoint`, for the template be.
- New variables in `defaults.yaml`: `ifdd_be_role_nodes_erase` and
  `ifdd_be_role_names_read`, shared by the templates be and keycloak.
- `ifdd_ui_other_backends`: backends whose objects the UI links to. For entries
  with `realm` the UI asks for the names over there; `ifdd_proxy_csp_ui` then
  allows these origins and the hidden sign-in frame of the UI. Needs the
  template ui with this variable.
- `prefix` in the description keeps several installations on one Docker host
  apart: it stands before every project slug and network and limits the proxy
  to the compose projects with it. Needs the template proxy with
  `ifdd_proxy_docker_constraints`, a new variable in `defaults.yaml`.
- `hosts.port` and `hosts.http_port` in the description set the ports of an
  installation. The HTTPS port then stands in every derived URL. Needs the
  templates proxy (`ifdd_proxy_public_port`) and keycloak that take a port.
  Without the new keys every value stays the same.
- New variable in `defaults.yaml`: `ifdd_proxy_public_port`.
- Integration tests of proxy, model and lab use the HTTPS port of the
  installation.

## [26.12.12] - 2026-12-13

- Version aligned across all ifdd-de repositories (26.12.12); demo, examples
  and README refer to `v26.12.12`.
- Version scheme in the texts: `YY.MM.XY` (before `YY.MM.N`).
- CI, job "update (demo)": from `v26.12.11` (before `v26.11.11`). The
  skip-listed examples of schema, type and unit and the sources and
  references of model differ after an update from a fresh create by design;
  they are listed as known differences.
- `.gitignore`: coverage data (`.coverage`, `.coverage.*`), as in be-core.
- `ifdd_proxy_tls_min_version` removed from `defaults.yaml` and the demo
  variables: the proxy template fixes TLS 1.3 (post-quantum key exchange).
  A description that still overrides it stops `compile` with "overrides of
  unknown variables: ifdd_proxy_tls_min_version"; delete the override.
- ts-api needs the unit service (catalogue `DEPENDENCIES`): ts-core converts
  values into the unit of the bounds with it. `ifdd_unit_url` is shared with
  ts-api.
- CI, job "update (demo)": the climate examples and `IFDD_UNIT_URL` in the
  `.env` of ts-api are known differences after an update.

## [26.12.11] - 2026-12-11

- Version aligned across all ifdd-de repositories (26.12.11). The demo and the
  stage examples use `templates.ref: v26.12.11`.
- Defaults follow the upstream images of the templates at 26.12.11: Traefik
  v3.8.2, nginx 1.30.9, Grafana 13.4.0, VictoriaMetrics v1.158.0, Kestra
  v2.0.15 (LTS line 2.0), Docker-in-Docker 29.10.2, minimal-notebook
  2026-12-07 (Python 3.14).
- Role names: keycloak takes the names be checks (`ifdd_be_role_public`,
  `ifdd_be_role_nodes_write`, `ifdd_be_role_nodes_read`); its own variables
  `ifdd_keycloak_role_public` and `ifdd_keycloak_role_nodes_write` are gone
  with keycloak 26.12.11, and with them the derivation and the check of
  `compile` from the unreleased state before. An override of these two names
  is now reported by `config check` as defined by no template; use the
  `ifdd_be_role_*` names. ui takes its role names from the same variables.
- New command `keycloak add-context-group PATTERN [--realm R] [--client C]`:
  the group `ctx_<pattern>` that grants a further context pattern (the pattern
  as a client role of the backend client, created if missing), as the realm
  generator of the keycloak template does for the context root. A second call
  changes nothing. Integration test against the real Keycloak (`tests: write`).
  Before, no tool created these groups; the old `keycloak_add_context_role.py`
  was not taken over.
- Context groups are named `ctx_<pattern>` (keycloak 26.12.11; before
  `ifdd_ctx_`): `demo load`, `add-context-group` and the integration tests.
- `down` and `status` pass an instance without the compose file of its
  environment, e.g. model from before 26.11.11 (no container then): `down`
  stops the rest, `--purge` deletes it; before, `down` stopped with an error
  (Backlog BL3, found on the demo server).
- `ca_certs` also go into `certs/` of ui, for npm in its build behind a
  TLS-intercepting web proxy (the local CA does not; ui calls no service
  through the proxy).
- `create` with `tls: own` and `ca_certs` no longer asks to put the CA bundle
  into `certs/` by hand; `ca_certs` does that.
- CI: the unit tests measure the coverage, lower bound 90 % (`[tool.coverage]`
  in `pyproject.toml`, without the integration tests). The update test starts
  at the previous release (`OLD_REF: v26.11.11`, moved on with every release),
  no longer with the Keycloak image of an older release. In the integration
  run the second server uses the further realm `dev`, whose roles and groups
  have other names than the defaults (`tools/ci/second_server.py`, RENAMED):
  a name fixed somewhere instead of taken from its variable fails there.

## [26.11.11] - 2026-11-24

- Version aligned across all ifdd-de repositories (26.11.11). The demo and
  the stage examples use `templates.ref: v26.11.11` for every template,
  without `templates.refs` or a `ref:` per service. A unit test keeps the stage
  examples at the release of the demo.
- Defaults follow the upstream images of the templates at 26.11.11: nginx
  1.30.8 (now `nginx/nginx-unprivileged`; `nginxinc` gets no newer releases),
  Traefik v3.8.0, oauth2-proxy v7.15.6, Keycloak 26.8.2, Grafana 13.3.1,
  VictoriaMetrics v1.157.0, Kestra v2.0.12, DinD 29.10.0 (wf, lab),
  `python:3.15-slim` (papermill runner), minimal-notebook 2026-11-23.
- Upgrade, Keycloak 26.8.2: the admin API accepts only tokens with the scope
  `kc-admin-api`. `ifdd-meta keycloak` logs in through `admin-cli` of the
  realm master, which Keycloak gives the scope. A realm imported before needs
  the scope for its user admin client by hand (keycloak 26.11.11, instance
  documentation, realm).
- Several servers: `services` may be a mapping with one block per service
  (`host:`, `external: true`, `ref:`); the list form stays valid. External
  services get host names and URLs but no instance, alias, DNS record or CA
  copy. `compile` stops when a local service lacks a dependency.
- `ca_certs` in the description: further CA certificates, copied as
  `certs/extra-<name>.crt`; ct gets one bundle file `certs/ca-bundle.crt`.
- `ifdd-meta keycloak secrets --realm R` prints the client secrets of a realm
  for a server with an external Keycloak; `create` there reads them from the
  file of the new setting `keycloak_secrets` (mode 0600).
- `config check` only notes a missing template that the description does not
  use.
- Integration tests trust the local CA and the extra CAs, and take the client
  secrets from that file when Keycloak is external.
- CI: a second installation on the same runner uses Keycloak, schema, type and
  unit of the first one.
- model is a web service (template 26.11.6): host label `model`, its own
  variables in the defaults, `build` pulls the nginx image (`just build` is not
  run), `up` starts it after unit, `down`, `status` and `logs` include it. The
  demo uses model 26.11.6 and lists `model.<suffix>` in `hosts.txt`.
- Upgrade: model needs template 26.11.6 or later (earlier versions have no
  compose files, so `build` and `up` fail). `update` lists the three new
  settings of `model/.env` (`IFDD_MODEL_HOST`, `IFDD_MODEL_CONTENT_DIR`,
  `IFDD_MODEL_DEV_PORT`); add them by hand. An installation with a host suffix
  needs a DNS record (or a hosts entry) for the new name; an installation
  without a suffix gives model a host in its block.
- Integration tests: model serves a LinkML source as `application/yaml` with
  CORS `*`, behind the proxy with its security headers.
- `files:` in the description: private files that `create` copies into the
  instances (`{from, to}`, target `<service>/<path>` of a local service), on the
  skip list of their instance; a target may replace a template file. `update`
  does not copy them again.
- Further realms: the values files `keycloak/realm/values_*.toml` from `files:`
  go to `realm/build_realm.py` in `create`; `compile` requires one per name of
  `extra_realms` (local Keycloak only) and none for another realm.
- oauth2-proxy trusts `ca_certs`: with `ca_certs`, `create` writes
  `proxy/certs/ca-bundle.crt` (local CA and `ca_certs`) and `compile` sets
  `ifdd_proxy_oauth2_proxy_ca_file` to it, so the login gate reaches a realm on
  another server.
- Upgrade: a description with `extra_realms` and a local Keycloak needs a values
  file per further realm in `files:`; `compile` stops without them.
- Every command runs with umask `0022`, whatever the umask of the shell (the
  stages use `0007`): rendered files stay readable for the containers that run
  as other users (Keycloak, nginx, Grafana). Copies of `files:` get `0644`
  (`0600` for secret-like targets), copies of `ca_certs` and the CA bundles
  `0644`.
- `protected: true` in the description: `down --purge` and `rebuild` refuse
  (a stage is only updated).
- `down --purge` keeps the database dumps `keycloak/backups/` in the persist
  directory (added to, never deleted, mode 0700); `create` puts them back.
- `keycloak add-user --realm R --grafana-role admin|editor|viewer`: a user of
  another realm of the same Keycloak, with the realm role behind a Grafana role.
- An explicit host of the proxy (the Traefik dashboard) gets a line in
  `hosts.txt`.
- Docs: `docs/multi-server.md` (stages prod, int, dev and a tools vServer), with
  the stage descriptions in `docs/examples/stages/` and the script
  `docs/examples/tools-vserver.sh` (setup, update, status over ssh without agent
  forwarding, `--dry-run`); both are covered by unit tests, the script also by
  shellcheck.
- CI: the integration run runs under umask `0007` (`tools/ci/umask0007.sh`).
- CI: the integration run has a further realm `dev` from a values file (through
  `files:`) and checks that Keycloak serves it; a further CA in `ca_certs` puts
  the login gate of wf onto the bundle (oauth2-proxy starts only if it reads
  the local CA from it).

## [26.11.5] - 2026-11-23

- `docs/demo-server.md`: the cron script sets `PATH` to `~/.local/bin` itself,
  so a first run in the shell that just installed uv finds it; the private env
  file is created with mode 0600 without changing the umask of the shell.
- `create` with Let's Encrypt empties `IFDD_CT_CA_BUNDLE` in `ct/.env`: the
  template points it at `/certs/ca.crt`, which only exists with a local CA, and
  ct then failed every HTTPS call (found on the demo server: `demo load` could
  not load the JSON-LD contexts).

## [26.11.4] - 2026-11-22

- `ifdd-meta rebuild [--demo] [--test] [--prune]`: `down --purge` (the persist
  paths stay), `create`, `build`, `up`, then optionally `demo load` and the
  integration tests; `--prune` deletes every image and the build cache after
  `down` and the build cache after `build`. Writes `rebuild-status.txt` into the persist directory; the
  first failing step stops the run with exit code 1. The integration run ends
  with it, with the options of the demo server.
- `docs/demo-server.md`: the public demo on its own server, rebuilt once a week
  by cron from the newest release of this repository.

## [26.11.3] - 2026-11-21

First release, in the release round of keycloak, proxy and lab 26.11.3.

- lab (JupyterHub, `ifdd-de/lab`) as an optional service: only when the
  description lists it. `compile` derives its host, the Keycloak client
  `ifdd-lab` and `ifdd_proxy_extra_networks` (its internal network `lab-net`),
  all empty without lab; overrides are now visible to the derived values.
  `create` copies the client secret into `lab/secrets/oidc_client_secret`
  (new, 0600) and the local CA into `lab/certs/`; `up` creates `lab-net` as an
  internal network and starts lab last; `down --purge` keeps the volume
  `dind-data` (the homes of the users). `demo load` puts `ifdd-demo` into the
  lab users group. Integration tests: login and groups of the hub, the notebook
  helper reads with the user's rights (403 without the context pattern), the
  services are reachable from a user server, the internet is not.
- `config/demo`: keycloak, proxy and lab at v26.11.3; a description whose
  `templates.ref` has no tag of lab needs a reference of lab under
  `templates.refs` for `config check`, also without lab.
- CI: GitHub Actions pinned to commit SHAs (version as comment),
  `persist-credentials: false` on every checkout.
- `ifdd-meta update [--check] [--only …]`: later template changes into the
  existing instances with `cruft update`, one commit per instance; the result
  equals a fresh `create` at the new references (shared values from the
  variables file, changed defaults the template owns such as `ifdd_ui_version`,
  the skip list of `create` kept against a growing list in cruft 2.16.0, new
  `*.dist` defaults into `.env` where the old default is still set). Stops at
  the first conflict and before anything if an instance has uncommitted changes
  or no Git repository.
- CI job `update (demo)`: create at v26.11.1, update to the demo's references,
  compare with a fresh create (`tools/ci/compare_instances.py`).

- Local test installation on macOS with Colima: guide `docs/local-macos-colima.md`.
- `create` makes every instance a local Git repository (one commit, no remote)
  for later `cruft update`; Git name and e-mail come from the configuration
  only. It stops, without a repository, if the template's `.gitignore` would let
  a secret-like file (`.env`, `secrets/*`, keys) into Git.
- `hosts.txt` is a marked block for `/etc/hosts` (`# BEGIN/END ifdd-meta <name>`)
  for short names and for `tls: local-ca`, also with a host suffix such as
  `demo.test`; DNS records only for public names.
- `ifdd-meta local-setup [--remove]`: prints the `sudo` commands for the
  `/etc/hosts` block and for trusting the local CA (macOS System keychain,
  Debian/Ubuntu `update-ca-certificates`), and the commands that undo them
  (the keychain entry is named by its SHA-256 fingerprint); runs nothing. The integration run executes the printed commands.
- `ifdd-meta demo load`: demo user `ifdd-demo` (created, or password set and
  missing groups added) and the ct pipelines `generate-energy-grid` and
  `generate-time-series`; the password comes from `IFDD_META_DEMO_PASSWORD`, a
  new one is written into `.env` (0600) and never shown. The integration run
  loads the demo data twice.
- `ifdd-meta up` first checks with a throwaway container of the Traefik image
  that the Docker daemon sees the work directory; a daemon in a VM (Colima)
  sees only shared directories and would mount empty directories instead.
- The demo user gets the realm role of a Grafana viewer (`ifdd_ts_role_viewer`)
  with ts; a browser test signs in to Grafana as the demo user.
- Browser tests outside Linux use the system trust store and are skipped with a
  hint if Chromium does not trust the local CA; a new test signs in as the demo
  user.
- The local Git server for wf runs in offline mode and without Gitea's weekly
  version check (`cron.update_checker`, on by default); an integration test
  reads its `app.ini`.

- Browser test of the ui without a read role: waits for the ui's hint
  (`role="status"`, ui 26.11.2) instead of a quiet network, then checks that
  no aspect is offered; the reader must not see the hint.
- The admin API helper logs in again once when its token has expired (401);
  a test session longer than the short-lived master token failed while
  deleting the test client (found by a counter-check run at v26.11.1).
- Templates at release 26.11.2 (keycloak, proxy, be, ui, ts-api, wf); the
  others stay at 26.11.1. The description takes `templates.refs` (service: ref)
  for templates without the tag of `templates.ref`; `compile` writes it into
  `ifdd-meta.yaml`, and both workflows use the reference of each template.
- Without wf, `compile` leaves `ifdd_keycloak_proxy_gate_hosts` empty: no host
  behind the login gate (keycloak 26.11.2 accepts that; 26.11.1 refused it).
- Design of the tool (`docs/design.md`).
- Package `ifdd-meta` with the command `ifdd-meta` (typer).
- Settings from the command line, `IFDD_META_*` environment variables, `.env`,
  `ifdd-meta.yaml` and built-in defaults, in this order; `ifdd-meta config show`
  lists every value with its source.
- Unit tests and the workflow `test.yml` (ruff, pytest on Python 3.11 to 3.14).
- `ifdd-meta compile`: writes `cookiecutter_all.yaml`, `ifdd-meta.yaml`,
  `.env.example` and `hosts.txt` from a short description; values not derived
  come from `src/ifdd_meta/data/defaults.yaml` (all template variables of
  v26.11.1 except the versions); `--check` compares only.
- `ifdd-meta config check`: the variables file against the `cookiecutter.json`
  of every template at the chosen reference.
- `config/demo/`: description of the public demo and its generated files.
- `ifdd-meta create [--only …] [--verbose]`: instances with `cruft create`
  and the skip lists of the templates, optional wheels, local CA, client
  secrets from `keycloak/.env` (taken over from `copy_secrets.py`); a log per
  run in `<workdir>/logs/`.
- Setting `tls` (`local-ca`, `letsencrypt`, `own`); `compile` writes it.
- `build`, `up`, `down [--purge]`, `status`, `logs --output DIR`; `down --purge`
  keeps the ACME state of the proxy, `create` restores it.
- `create`: `IFDD_META_WF_GIT_TOKEN` into wf as `SECRET_GIT_TOKEN`.
- Local Git server for the flows of wf (`wf_git: local`, the default of a
  description with wf): Gitea (`gitea/gitea:1.27.3-rootless`, SQLite, no SSH,
  no registration, sign-in required) behind the proxy under the host `git`.
  `compile` adds the host to the internal hosts, `hosts.txt` and
  `ifdd_wf_git_url`; `create` writes its Compose project; `up` starts it before
  wf and creates user, repository (first commit on the branch) and token
  (scopes `write:repository,write:user`; into `wf/secrets/kestra.env`), never
  showing the token. `wf_git: external`
  keeps `IFDD_META_WF_GIT_TOKEN` and the overrides.
- Integration run: wf starts too; host names below `ci.test`; checks of
  `https://wf.ci.test/` (login gate) and `https://git.ci.test/api/healthz`; on
  failure the error lines of the containers and the Kestra logs of the Git
  flows, with secrets masked (`tools/ci/show_errors.py`, `kestra_logs.py`).
- `compile` warns about short host names with wf: Java clients send no SNI for
  names without a dot, and the production proxy refuses such handshakes.
- Workflow `integration.yml`: create, build and start an installation with the
  real images on a GitHub runner (wf not started yet), check every service
  through the proxy, keep logs and measurements; `tools/ci/scrub_secrets.py`
  removes artefacts that contain a generated secret.
- `compile`: `ifdd_keycloak_proxy_gate_hosts` always names the wf host, because
  the keycloak hook of v26.11.1 rejects an empty value.
- `ifdd-meta test [-k] [-x] [-v] [--junit FILE]`: integration tests in the
  package (`src/ifdd_meta/integration/`, pytest without assertion rewriting):
  Keycloak, be, ts-api, schema/type/unit, proxy headers and dashboard, Grafana
  data sources, ct pipelines, Git round trip of wf. Setting `tests`
  (`read` by default, `compile` writes it; `write` adds test data and a
  temporary service client with the pattern `ops.example.ifdd.de`).
- Browser tests (Playwright, extra `browser`): logins through Keycloak into ui,
  Grafana and wf with two temporary users, each check with its counter-check;
  `ifdd-meta test --screenshots DIR` keeps screenshots of failures.
- `ifdd-meta keycloak add-user`: user with a generated password (new 0600
  file), groups, realm and client roles, `--temporary`.
- `ifdd-meta keycloak add-client`: service client with client roles, scope
  mappings and default scopes through the admin API; secret into a new 0600 file.
- pytest is a runtime dependency; the compose file of the Git server is package
  data.
- Integration run: `ifdd-meta test` with `IFDD_META_TESTS=write`, JUnit report as
  artefact.
- Workflow `test.yml`, job `config (demo)`: generated files up to date,
  `config check` against GitHub, every template renders with the generated
  variables.
