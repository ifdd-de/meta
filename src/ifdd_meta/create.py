"""``ifdd-meta create``: the instances of an installation, ready to build.

Per service ``cruft create`` with the skip list and the chosen reference; then
optional wheels, the local CA (TLS mode ``local-ca``) and the client secrets
from ``keycloak/.env``. ``create`` makes the instances that are missing;
existing ones are never overwritten, ``update`` takes changes to them. At the end
every instance becomes a local Git repository (no remote) with a first commit,
so that ``cruft update`` can merge later template changes.
"""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
from collections.abc import Callable, Iterable
from pathlib import Path, PurePosixPath

import yaml

from . import copysecret, gitserver
from .catalogue import CA_BUNDLE, CATALOGUE, EXTRA_CA_PREFIX, SERVICES, having
from .description import realm_files
from .runner import Run, StepError
from .settings import Settings
from .templates import location

STATE_DIR = ".ifdd-meta"
#: umask of every ifdd-meta command (cli.py): rendered files 0644, directories 0755.
UMASK = 0o022
#: Mode of copied certificates and of files: targets that are no secrets.
PUBLIC_MODE = 0o644
#: Mode of files: targets that look like secrets (secret_like).
SECRET_MODE = 0o600
WF_GIT_TOKEN = "IFDD_META_WF_GIT_TOKEN"
STATE_FILE = "instances.json"


class CreateError(RuntimeError):
    """create cannot start or continue; nothing is overwritten."""


def state_path(settings: Settings) -> Path:
    return settings["workdir"] / STATE_DIR / STATE_FILE


def load_state(settings: Settings) -> dict[str, str]:
    """Instance directory (relative to the work directory) per service."""
    path = state_path(settings)
    if not path.is_file():
        return {}
    return json.loads(path.read_text(encoding="utf-8"))


def _save_state(settings: Settings, state: dict[str, str]) -> None:
    path = state_path(settings)
    path.parent.mkdir(parents=True, exist_ok=True)
    ordered = {key: state[key] for key in (*SERVICES, "git") if key in state}
    path.write_text(json.dumps(ordered, indent=2) + "\n", encoding="utf-8")


def removed(settings: Settings, state: dict[str, str] | None = None) -> tuple[str, ...]:
    """Services with an instance that the settings no longer name."""
    state = load_state(settings) if state is None else state
    return tuple(
        service
        for service in SERVICES
        if service in state
        and service not in settings["services"]
        and (settings["workdir"] / state[service]).is_dir()
    )


def removed_note(settings: Settings, service: str) -> str:
    path = settings["workdir"] / load_state(settings)[service]
    return (
        f"{service}: no longer in the description; stop it with 'ifdd-meta down --only {service}'. "
        f"Its instance ({path}) and its data stay"
    )


def select(
    settings: Settings, only: Iterable[str] | None, also: Iterable[str] = ()
) -> tuple[str, ...]:
    """The services a command works on; ``also``: allowed besides those of the settings."""
    services = (*settings["services"], *also)
    if not only:
        return services
    wanted = set(only)
    unknown = wanted - set(services)
    if unknown:
        raise CreateError(f"not among the services of the settings: {', '.join(sorted(unknown))}")
    return tuple(service for service in services if service in wanted)


def create(
    settings: Settings,
    run: Run,
    only: Iterable[str] | None = None,
    is_root: Callable[[], bool] = lambda: os.geteuid() == 0,
) -> dict[str, str]:
    variables = settings["variables"]
    workdir: Path = settings["workdir"]
    state = load_state(settings)
    services = _to_create(settings, state, select(settings, only), run)
    if not services:
        run.overview("Every instance exists; 'ifdd-meta update' takes changes to them")
        return state
    if not variables.is_file():
        raise CreateError(f"variables file not found: {variables}")
    refusing = having("refuses_root")
    if is_root() and any(service in refusing for service in services):
        raise CreateError(
            f"run as a normal user: the hooks of {', '.join(refusing)} refuse root "
            "(they write the user's ids for files on the host)"
        )
    _require_git_identity(workdir)
    existing = [s for s in state if s not in services]
    _require_client_secrets(settings, state, services)
    workdir.mkdir(parents=True, exist_ok=True)

    for service in services:
        ref = settings.ref(service)
        run.overview(f"Creating {service} ({ref})")
        before = _directories(workdir)
        skip_paths = [*CATALOGUE[service].skip, *_own_targets(settings, service)]
        skips = [argument for path in skip_paths for argument in ("--skip", path)]
        run.command(
            [
                sys.executable,
                "-m",
                "cruft",
                "create",
                "--no-input",
                "--checkout",
                ref,
                "--config-file",
                variables,
                "--output-dir",
                workdir,
                *skips,
                location(settings["templates.source"], service),
            ],  # fmt: skip
            cwd=workdir,
        )
        new = sorted(_directories(workdir) - before)
        if len(new) != 1:
            raise StepError(f"{service}: expected one new directory in {workdir}, found {new}")
        state[service] = new[0]
        _save_state(settings, state)
        run.note(f"{service}: {workdir / new[0]}")
        _restore_persistent(settings, service, workdir / new[0], run)

    _copy_wheels(settings, state, services, run)
    _certificates(settings, state, services, run)
    _extra_ca(settings, state, services, run)
    _secrets(settings, state, run)
    if settings["wf_git"] == "local":
        if "wf" in services:
            network = _variables(settings)["ifdd_proxy_network"]
            gitserver.prepare(workdir, settings["installation"], settings["git_host"], network, run)
            state["git"] = gitserver.DIRECTORY
            _save_state(settings, state)
    else:
        _wf_git_token(settings, state, run)
    _private_files(settings, state, services, run)
    for service in services:
        _commit(workdir / state[service], service, settings.ref(service), run)
    if existing:
        run.overview("Now run 'ifdd-meta update': existing instances may need the new services")
    if "keycloak" in existing and "wf" in services:
        run.overview(
            "wf: its login gate is new to keycloak and proxy; some steps are left to you: "
            "README of ifdd-meta, 'Change the services'"
        )
    return state


def _to_create(settings: Settings, state, services: tuple[str, ...], run: Run) -> tuple[str, ...]:
    """The services without an instance. A half-made one (no Git repository yet) is an error."""
    missing, half_made = [], []
    for service in services:
        path = settings["workdir"] / state[service] if service in state else None
        if path is None or not path.exists():
            missing.append(service)
        elif not (path / ".git").exists():
            half_made.append(str(path))
        else:
            run.note(f"{service}: exists ({path})")
    if half_made:
        raise CreateError(
            f"no Git repository in {', '.join(half_made)}: an earlier 'create' stopped before "
            "the end; delete these directories and run 'create' again"
        )
    return tuple(missing)


def _require_client_secrets(settings: Settings, state, services: tuple[str, ...]) -> None:
    """An existing Keycloak must have the clients of the new services (its realm is imported
    only once); checked before anything is created."""
    if "keycloak" not in state or "keycloak" in services:
        return
    source = settings["workdir"] / state["keycloak"] / ".env"
    for service in services:
        secret = CATALOGUE[service].client_secret
        if secret is None:
            continue
        try:
            copysecret.read_env(source, secret.variable)
        except copysecret.SecretError as error:
            raise CreateError(
                f"{service}: {error}. The realm was imported before {service} belonged to the "
                "installation: add its client to the realm (docs/en/realm.md of the keycloak "
                "instance), put the secret there and run 'create' again"
            ) from None


#: Run git with the identity of the user's configuration only (no guessed address).
GIT = ("git", "-c", "user.useConfigOnly=true")
#: Files below secrets/ that templates keep in Git.
SECRET_PLACEHOLDERS = frozenset({"README.md", ".gitkeep"})


def _require_git_identity(directory: Path) -> None:
    """Every instance becomes a Git repository; its first commit needs name and e-mail."""
    directory = directory if directory.is_dir() else Path.cwd()
    for variable in ("GIT_AUTHOR_IDENT", "GIT_COMMITTER_IDENT"):
        result = subprocess.run(
            [*GIT, "var", variable], cwd=directory, capture_output=True, check=False
        )
        if result.returncode != 0:
            raise CreateError(
                "Git needs a name and an e-mail address for the first commit of every "
                "instance: git config --global user.name '…'; "
                "git config --global user.email '…'"
            )


def secret_like(path: str) -> bool:
    """A tracked path that would put a secret into Git."""
    parts = PurePosixPath(path).parts
    name = parts[-1]
    if name == ".env" or name.endswith((".key", ".pem", ".htpasswd")) or name == "acme.json":
        return True
    return (
        "secrets" in parts[:-1] and name not in SECRET_PLACEHOLDERS and not name.endswith(".dist")
    )


def _commit(path: Path, service: str, ref: str, run: Run) -> None:
    """Make the instance a local Git repository without a remote, for ``cruft update``.

    The templates' .gitignore keeps secrets, certificates and data out; if a
    secret-like file would be committed nevertheless, nothing is committed.
    """
    run.command([*GIT, "init", "-q", "-b", "main"], cwd=path)
    run.command([*GIT, "add", "--all"], cwd=path)
    listed = subprocess.run(
        [*GIT, "ls-files", "-z"], cwd=path, capture_output=True, text=True, check=True
    )
    leaks = sorted(name for name in listed.stdout.split("\0") if name and secret_like(name))
    if leaks:
        shutil.rmtree(path / ".git")
        raise CreateError(
            f"{service}: the .gitignore of the template would let these files into Git: "
            f"{', '.join(leaks)}; the instance stays without a Git repository"
        )
    message = f"Create {service} from its template at {ref}"
    run.command([*GIT, "commit", "-q", "-m", message], cwd=path)
    run.note(f"{service}: Git repository with the first commit")


def _variables(settings: Settings) -> dict:
    return yaml.safe_load(settings["variables"].read_text(encoding="utf-8"))["default_context"]


def _restore_persistent(settings: Settings, service: str, path: Path, run: Run) -> None:
    """Put files and directories kept by "down --purge" back into a new instance."""
    for relative in CATALOGUE[service].persist:
        kept = settings["persist"] / service / relative
        if kept.is_dir():  # e.g. the database dumps of keycloak, for adm_backup_restore.sh
            shutil.copytree(kept, path / relative, dirs_exist_ok=True)
            run.overview(f"Restored {service}/{relative}/ from {settings['persist']}")
        elif kept.is_file():
            target = path / relative
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(kept, target)
            target.chmod(0o600)
            run.overview(f"Restored {service}/{relative} from {settings['persist']}")


def _directories(path: Path) -> set[str]:
    return {entry.name for entry in path.iterdir() if entry.is_dir() and entry.name != STATE_DIR}


def _copy_wheels(settings: Settings, state, services, run: Run) -> None:
    for package, source in settings["wheels"].items():
        service = next(s for s in having("wheel") if CATALOGUE[s].wheel.package == package)
        if service not in services:
            continue
        pattern = CATALOGUE[service].wheel.pattern
        wheels = sorted(Path(source).glob(pattern))
        if not wheels:
            raise CreateError(f"wheels.{package}: no {pattern} in {source}")
        target = settings["workdir"] / state[service] / "wheels"
        run.overview(f"Copying the {package} wheel into {service}")
        target.mkdir(exist_ok=True)
        for wheel in wheels:
            shutil.copy2(wheel, target / wheel.name)
            run.note(f"{wheel} -> {target}")


def _certificates(settings: Settings, state, services, run: Run) -> None:
    workdir: Path = settings["workdir"]
    mode = settings["tls"]
    if mode == "letsencrypt":
        _system_trust(settings, state, run)
        return
    if "proxy" not in state:
        return
    proxy = workdir / state["proxy"]
    ca = proxy / "certs" / "ca.crt"
    if mode == "own":
        if settings["ca_certs"]:
            # _extra_ca puts the CAs into certs/ of every service that needs them
            run.overview(
                "TLS mode own: the certificate and key of the proxy belong into "
                "proxy/certs/ (e.g. through files:); the CAs come from ca_certs"
            )
        else:
            run.overview(
                "TLS mode own: put the certificates into proxy/certs/ and the CA bundle "
                f"into certs/ of {', '.join(having('trusts_ca'))}"
            )
        return
    if "proxy" in services:
        run.overview("Creating the local CA and the certificate of the proxy")
        run.command(["./adm_01_certs.sh"], cwd=proxy)
    if not ca.is_file():
        raise CreateError(f"local CA missing: {ca}")
    for service in having("trusts_ca"):
        if service in services and service in state:
            target = workdir / state[service] / "certs"
            if not target.is_dir():
                raise CreateError(f"{service}: directory missing: {target}")
            shutil.copy2(ca, target / "ca.crt")
            (target / "ca.crt").chmod(PUBLIC_MODE)
            run.note(f"{ca} -> {target}")
    run.overview(f"Local CA: {ca} (trust it in the browser or the operating system)")


def _system_trust(settings: Settings, state, run: Run) -> None:
    """Let's Encrypt: no local CA, so settings that name its file must be empty."""
    for service in having("ca_setting"):
        if service not in state:
            continue
        setting = CATALOGUE[service].ca_setting
        target = settings["workdir"] / state[service] / setting.path
        if copysecret.clear_env(target, setting.variable):
            what = f"{service}/{setting.path}: {setting.variable}"
            run.overview(f"{what} emptied (Let's Encrypt: system trust)")


def _extra_ca(settings: Settings, state, services, run: Run) -> None:
    """The setting ca_certs into certs/ of every CA user (and of ui for its build);
    one bundle for ct and proxy."""
    certs = settings["ca_certs"]
    if not certs:
        return
    for cert in certs:
        if not cert.is_file():
            raise CreateError(f"ca_certs: file not found: {cert}")
    workdir: Path = settings["workdir"]
    local = workdir / state["proxy"] / "certs" / "ca.crt" if "proxy" in state else None
    parts = [local] if settings["tls"] == "local-ca" and local and local.is_file() else []
    bundle_text = "".join(
        p.read_text(encoding="utf-8").rstrip("\n") + "\n" for p in [*parts, *certs]
    )
    for service in (*having("trusts_ca"), *having("build_ca")):
        if service not in services or service not in state:
            continue
        target = workdir / state[service] / "certs"
        target.mkdir(exist_ok=True)
        for cert in certs:
            copy = target / f"{EXTRA_CA_PREFIX}{cert.stem}.crt"
            shutil.copy2(cert, copy)
            copy.chmod(PUBLIC_MODE)  # read by containers of other users (Grafana)
        run.overview(f"CA certificates ({len(certs)}) -> {service}/certs/")
    for service in having("ca_setting"):
        if service not in services or service not in state or settings["tls"] == "letsencrypt":
            continue  # with Let's Encrypt ct keeps the system trust store
        _write_public(workdir / state[service] / "certs" / CA_BUNDLE, bundle_text)
        setting = CATALOGUE[service].ca_setting
        path = workdir / state[service] / setting.path
        copysecret.set_env(path, setting.variable, f"/certs/{CA_BUNDLE}")
        run.overview(f"{service}/{setting.path}: {setting.variable}=/certs/{CA_BUNDLE}")
    if "proxy" in services and "proxy" in state:
        # oauth2-proxy (login gate) calls the realm, perhaps on another server; compile
        # names this file in ifdd_proxy_oauth2_proxy_ca_file when ca_certs is set.
        target = workdir / state["proxy"] / "certs"
        target.mkdir(exist_ok=True)
        _write_public(target / CA_BUNDLE, bundle_text)
        run.overview(f"proxy/certs/{CA_BUNDLE}: CA bundle for oauth2-proxy")


def _write_public(path: Path, text: str) -> None:
    path.write_text(text, encoding="utf-8")
    path.chmod(PUBLIC_MODE)


def _own_targets(settings: Settings, service: str) -> list[str]:
    """Paths inside the instance of service that the setting files writes (for the skip list)."""
    prefix = f"{service}/"
    return [
        target.removeprefix(prefix) for target in settings["files"] if target.startswith(prefix)
    ]


def _private_files(settings: Settings, state, services, run: Run) -> None:
    """The setting files into the instances; then the realm files of keycloak."""
    workdir: Path = settings["workdir"]
    for target, source in settings["files"].items():
        service, _, inside = target.partition("/")
        if service not in settings["services"] or not inside:
            raise CreateError(f"files: {target}: not <service>/<path> of a local service")
        if service not in services or service not in state:
            continue
        if not source.is_file():
            raise CreateError(f"files: {target}: source not found: {source}")
        destination = workdir / state[service] / inside
        if destination.exists():
            run.overview(f"{target}: replaces the template file (now on the skip list)")
        destination.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(source, destination)
        # whatever the mode of the source: readable for the containers, unless a secret
        destination.chmod(SECRET_MODE if secret_like(inside) else PUBLIC_MODE)
        run.overview(f"Copied {source.name} -> {target}")
    realms = realm_files(list(settings["files"].items()))
    if realms and "keycloak" in services and "keycloak" in state:
        inside = [target.removeprefix("keycloak/") for target in realms]
        run.overview(f"Building the realm import files of {len(inside)} further realm(s)")
        run.command(
            [sys.executable, "realm/build_realm.py", "--values", *inside],
            cwd=workdir / state["keycloak"],
        )


def _keycloak_source(settings: Settings, state) -> Path | None:
    """Where the client secrets come from: the own keycloak/.env or the setting keycloak_secrets."""
    if "keycloak" in state:
        return settings["workdir"] / state["keycloak"] / ".env"
    if "keycloak" not in settings["external"]:
        return None
    source: Path = settings["keycloak_secrets"]
    if not source.is_file():
        raise CreateError(
            f"keycloak_secrets: {source} missing; write it with 'ifdd-meta keycloak secrets "
            "--realm <realm>' on the server of Keycloak (mode 0600)"
        )
    if source.stat().st_mode & 0o077:
        raise CreateError(f"keycloak_secrets: {source} must be readable by its owner only (0600)")
    return source


def _secrets(settings: Settings, state, run: Run) -> None:
    source = _keycloak_source(settings, state)
    if source is None:
        return
    workdir: Path = settings["workdir"]
    for service in having("client_secret"):
        if service not in state:
            continue
        secret = CATALOGUE[service].client_secret
        variable, kind, path, name = secret.variable, secret.kind, secret.path, secret.name
        target = workdir / state[service] / path
        if kind == "file" and not target.exists():
            run.note(f"{service}/{path} does not exist: the instance does not use {variable}")
            continue
        value = copysecret.read_env(source, variable)
        if kind == "file":
            changed = copysecret.write_file(target, value)
        elif kind == "new-file":
            # As the template's README asks (install -m 600); its readers run as root.
            changed = copysecret.write_file(target, value, new_mode=0o600)
        else:
            changed = copysecret.write_env(target, name, value, kestra=kind == "kestra")
        what = f"{variable} -> {service}/{path}" + (f" ({name})" if name else "")
        run.overview(f"Secret {what}" + ("" if changed else " (unchanged)"))


def _wf_git_token(settings: Settings, state, run: Run) -> None:
    """IFDD_META_WF_GIT_TOKEN (environment or .env) into wf as SECRET_GIT_TOKEN."""
    token = settings.secrets.get(WF_GIT_TOKEN)
    if "wf" not in state or not token:
        return
    target = settings["workdir"] / state["wf"] / "secrets" / "kestra.env"
    changed = copysecret.write_env(target, "GIT_TOKEN", token, kestra=True)
    run.overview(
        f"Secret {WF_GIT_TOKEN} -> wf/secrets/kestra.env (GIT_TOKEN)"
        + ("" if changed else " (unchanged)")
    )
