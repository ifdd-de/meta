"""The short description of an installation that ``ifdd-meta compile`` reads.

Everything about a service stands in its block below ``services``; a service without
a block does not exist. ``overrides`` is for the variables that belong to no service of
the installation. ``_outdated`` names the places of the form before 26.12.14.
"""

from __future__ import annotations

import fnmatch
import re
import tomllib
from dataclasses import dataclass, field
from pathlib import Path, PurePosixPath
from typing import Any

import yaml

from .catalogue import CATALOGUE, DASHBOARD_LABEL, GIT_LABEL, SERVICES, owner, prefix
from .settings import TLS_MODES, WF_GIT_MODES

_LABEL = re.compile(r"[a-z0-9]([a-z0-9-]{0,61}[a-z0-9])?")
_REALM = re.compile(r"[a-z0-9][a-z0-9_-]*")
_EMAIL = re.compile(r"[^@\s]+@[^@\s]+\.[^@\s]+")
_TOP = {
    "installation", "hosts", "tls", "contact", "realm", "extra_realms",
    "context_root", "services", "templates", "overrides", "ca_certs", "files", "prefix",
    "protected",
}  # fmt: skip
_BLOCK_KEYS = {"host", "external", "ref", "settings"}
#: Only in the block of wf: where its flows live (WF_GIT_MODES).
_WF_KEYS = {"git"}
#: Targets of files: that keycloak/realm/build_realm.py turns into realm import files.
REALM_VALUES = "keycloak/realm/values_*.toml"
#: Targets that files: must not write: made by create (.env from the *.dist file,
#: with its secrets) or by cruft and Git.
_FORBIDDEN_TARGETS = {".env", ".cruft.json"}


class DescriptionError(ValueError):
    """The description is missing, unreadable or invalid."""


@dataclass(frozen=True)
class Description:
    path: Path
    installation: str
    suffix: str  # empty: short host names
    tls: str
    contact: str
    realm: str
    extra_realms: tuple[str, ...]
    context_root: str
    services: tuple[str, ...]
    ref: str
    #: variable -> value, from the settings of the blocks and from overrides
    overrides: dict[str, str] = field(default_factory=dict)
    #: variable -> where the description sets it, for messages
    places: dict[str, str] = field(default_factory=dict)
    wf_git: str = "local"
    #: service -> Git reference (ref of its block), for templates without a tag of ``ref``
    refs: dict[str, str] = field(default_factory=dict)
    #: host label -> full name (host of a service block); others use the suffix.
    names: dict[str, str] = field(default_factory=dict)
    #: services that run on another server (external: true in their block)
    external: tuple[str, ...] = ()
    #: CA certificates (paths relative to the description) the services trust
    ca_certs: tuple[str, ...] = ()
    #: private files: (target "<service>/<path>", source relative to the description)
    files: tuple[tuple[str, str], ...] = ()
    #: a stage: down --purge and rebuild refuse
    protected: bool = False
    #: HTTPS port of the public URLs and published HTTP port (hosts.port, hosts.http_port)
    port: int = 443
    http_port: int = 80
    #: prefix of project names and networks, for several installations on one Docker host
    prefix: str = ""

    def host(self, label: str) -> str:
        if label in self.names:
            return self.names[label]
        return f"{label}.{self.suffix}" if self.suffix else label

    def netloc(self, label: str) -> str:
        """Host and, unless it is 443, the port: what stands in a URL."""
        return self.host(label) if self.port == 443 else f"{self.host(label)}:{self.port}"

    def url(self, label: str) -> str:
        return f"https://{self.netloc(label)}"


def load(path: Path) -> Description:
    try:
        data = yaml.safe_load(path.read_text(encoding="utf-8"))
    except OSError as error:
        raise DescriptionError(f"{path}: {error.strerror}") from None
    except yaml.YAMLError as error:
        raise DescriptionError(f"{path}: not valid YAML: {error}") from None
    if not isinstance(data, dict):
        raise DescriptionError(f"{path}: expected a mapping at the top level")
    outdated = _outdated(data)
    if outdated:
        raise DescriptionError(
            f"{path}: this is the form before 26.12.14; change these places:\n"
            + "\n".join(f"  {line}" for line in outdated)
        )
    unknown = set(data) - _TOP
    if unknown:
        raise DescriptionError(f"{path}: unknown keys: {', '.join(sorted(unknown))}")

    def text(key: str, default: str | None = None) -> str:
        value = data.get(key, default)
        if not isinstance(value, str) or not value.strip():
            raise DescriptionError(f"{path}: {key} must be a non-empty text")
        return value.strip()

    installation = text("installation")
    if not _LABEL.fullmatch(installation):
        raise DescriptionError(f"{path}: installation must be a lower-case name: {installation!r}")

    hosts = data.get("hosts") or {}
    if not isinstance(hosts, dict) or set(hosts) - {"suffix", "port", "http_port"}:
        raise DescriptionError(f"{path}: hosts takes only 'suffix', 'port' and 'http_port'")
    port, http_port = (_port(path, hosts, k, d) for k, d in (("port", 443), ("http_port", 80)))
    if port == http_port:
        raise DescriptionError(f"{path}: hosts.port and hosts.http_port must differ")
    prefix = data.get("prefix", "")
    if not isinstance(prefix, str) or (prefix and not _LABEL.fullmatch(prefix)):
        raise DescriptionError(f"{path}: prefix must be a lower-case name: {prefix!r}")
    suffix = hosts.get("suffix") or ""
    if not isinstance(suffix, str) or (suffix and not _is_domain(suffix)):
        raise DescriptionError(f"{path}: hosts.suffix must be a domain name or empty: {suffix!r}")

    tls = data.get("tls", "local-ca")
    if tls not in TLS_MODES:
        raise DescriptionError(f"{path}: tls must be one of {', '.join(TLS_MODES)}: {tls!r}")
    contact = text("contact", "admin@example.org")
    if not _EMAIL.fullmatch(contact):
        raise DescriptionError(f"{path}: contact must be an e-mail address: {contact!r}")
    realm = text("realm", "ifdd")
    extra = data.get("extra_realms") or []
    if not isinstance(extra, list) or not all(isinstance(r, str) for r in extra):
        raise DescriptionError(f"{path}: extra_realms must be a list of names")
    for name in [realm, *extra]:
        if not _REALM.fullmatch(name) or name == "master":
            raise DescriptionError(f"{path}: invalid realm name {name!r}")
    if len({realm, *extra}) != len(extra) + 1:
        raise DescriptionError(f"{path}: realm names must not repeat")

    context_root = text("context_root", "ifdd.de")
    if not _is_domain(context_root) or context_root != context_root.lower():
        raise DescriptionError(f"{path}: context_root must be a lower-case dotted name")

    templates = data.get("templates") or {}
    if not isinstance(templates, dict) or set(templates) - {"ref"}:
        raise DescriptionError(f"{path}: templates takes only 'ref'")
    ref = templates.get("ref", "main")
    if not isinstance(ref, str) or not ref.strip():
        raise DescriptionError(f"{path}: templates.ref must be a non-empty text")

    blocks = _blocks(path, data.get("services"))
    services, external, names = blocks.services, blocks.external, blocks.names

    ca_certs = data.get("ca_certs") or []
    if not isinstance(ca_certs, list) or not all(isinstance(c, str) and c for c in ca_certs):
        raise DescriptionError(f"{path}: ca_certs must be a list of files")
    for cert in ca_certs:
        if not (path.parent / cert).is_file():
            raise DescriptionError(f"{path}: ca_certs: file not found: {cert}")
    if len({Path(c).stem for c in ca_certs}) != len(ca_certs):
        raise DescriptionError(f"{path}: ca_certs: file names must differ")

    protected = data.get("protected", False)
    if not isinstance(protected, bool):
        raise DescriptionError(f"{path}: protected must be true or false")
    files = _files(path, data.get("files"), services)
    _check_realm_files(path, files, services, realm, extra)

    if tls == "letsencrypt" and not (suffix or names):
        raise DescriptionError(
            f"{path}: tls letsencrypt needs public names: hosts.suffix or a host per service"
        )
    _check_hosts(path, services, external, names, suffix, blocks.wf_git)
    _check_dependencies(path, services, external)
    _check_port(path, port, tls, services)

    overrides = data.get("overrides") or {}
    if not isinstance(overrides, dict):
        raise DescriptionError(f"{path}: overrides must be a mapping")
    values, places = dict(blocks.settings), dict(blocks.places)
    for key, value in overrides.items():
        places[str(key)] = f"overrides.{key}"
        values[str(key)] = _value(path, places[str(key)], value)

    return Description(
        path=path,
        installation=installation,
        suffix=suffix,
        tls=tls,
        contact=contact,
        realm=realm,
        extra_realms=tuple(extra),
        context_root=context_root,
        services=tuple(s for s in SERVICES if s in services),
        ref=ref.strip(),
        overrides=values,
        places=places,
        wf_git=blocks.wf_git,
        refs={s: blocks.refs[s] for s in SERVICES if s in blocks.refs},
        names=names,
        external=tuple(s for s in SERVICES if s in external),
        ca_certs=tuple(ca_certs),
        files=tuple(files),
        protected=protected,
        port=port,
        http_port=http_port,
        prefix=prefix,
    )


def _port(path: Path, hosts: dict, key: str, default: int) -> int:
    value = hosts.get(key, default)
    if isinstance(value, bool) or not isinstance(value, int) or not 1 <= value <= 65535:
        raise DescriptionError(f"{path}: hosts.{key} must be a port number: {value!r}")
    return value


def _check_port(path: Path, port: int, tls: str, services: list[str]) -> None:
    """What needs port 443: Let's Encrypt and the services with a host variable only."""
    if port == 443:
        return
    if tls == "letsencrypt":
        raise DescriptionError(f"{path}: hosts.port: tls letsencrypt needs port 443")
    fixed = [s for s in SERVICES if s in services and CATALOGUE[s].port_443_only]
    if fixed:
        raise DescriptionError(
            f"{path}: hosts.port: {', '.join(fixed)} build their URLs without a port; use 443"
        )


def _outdated(data: dict) -> list[str]:
    """Every place in the form before 26.12.14, each with what to write instead."""
    lines = []
    services = data.get("services")
    if isinstance(services, list):
        blocks = " ".join(f"{service}: {{}}," for service in services).rstrip(",")
        lines.append(f"services: write a block per service, one per line: {blocks}")
    named = set(map(str, services)) if isinstance(services, list | dict) else set(SERVICES)
    if "wf_git" in data:
        lines.append(f"wf_git: write services.wf.git: {data['wf_git']}")
    templates = data.get("templates")
    refs = templates.get("refs") if isinstance(templates, dict) else None
    if isinstance(refs, dict):
        lines += [f"templates.refs.{s}: write services.{s}.ref: {ref}" for s, ref in refs.items()]
    elif isinstance(templates, dict) and "refs" in templates:
        lines.append("templates.refs: write ref: in the block of each service")
    overrides = data.get("overrides")
    for variable, value in overrides.items() if isinstance(overrides, dict) else ():
        service = owner(str(variable))
        if service in named:
            key = str(variable).removeprefix(prefix(service))
            place = "host" if key == "host" else f"settings.{key}"
            chosen = f": {value[0]} (only the selected entry)" if isinstance(value, list) else ""
            lines.append(f"overrides.{variable}: write services.{service}.{place}{chosen}")
    return lines


@dataclass
class _Blocks:
    """What the blocks below ``services`` say."""

    services: list[str] = field(default_factory=list)
    external: list[str] = field(default_factory=list)
    names: dict[str, str] = field(default_factory=dict)
    refs: dict[str, str] = field(default_factory=dict)
    settings: dict[str, str] = field(default_factory=dict)
    places: dict[str, str] = field(default_factory=dict)
    wf_git: str = "local"


def _blocks(path: Path, raw: Any) -> _Blocks:
    """One block per service with host, external, ref and settings."""
    if not raw:
        raise DescriptionError(
            f"{path}: services: name every service of the installation in a block of its own, "
            "e.g. 'proxy: {}'; docs/examples/ has descriptions to copy"
        )
    if not isinstance(raw, dict):
        raise DescriptionError(f"{path}: services must be a mapping of service blocks")
    found = _Blocks()
    for name, block in raw.items():
        where = f"{path}: services.{name}"
        block = {} if block is None else block
        if not isinstance(block, dict):
            raise DescriptionError(f"{where}: expected a block ({', '.join(_BLOCK_KEYS)}) or {{}}")
        if name != GIT_LABEL and name not in SERVICES:
            raise DescriptionError(f"{where}: unknown service")
        unknown = set(block) - _BLOCK_KEYS - (_WF_KEYS if name == "wf" else set())
        if unknown:
            raise DescriptionError(f"{where}: unknown keys: {', '.join(sorted(map(str, unknown)))}")
        host = block.get("host")
        if host is not None and (not isinstance(host, str) or not _is_domain(host)):
            raise DescriptionError(f"{where}.host must be a domain name: {host!r}")
        if name == GIT_LABEL:  # the local Git server of wf: a host, nothing else
            if set(block) - {"host"} or host is None:
                raise DescriptionError(f"{where}: the Git server of wf takes only a host")
            found.names[GIT_LABEL] = host
            continue
        is_external = block.get("external", False)
        if not isinstance(is_external, bool):
            raise DescriptionError(f"{where}.external must be true or false")
        label = CATALOGUE[name].host
        if is_external and not label:
            raise DescriptionError(f"{where}: only a service with a host can be external")
        if "ref" in block:
            if not isinstance(block["ref"], str) or not block["ref"].strip():
                raise DescriptionError(f"{where}.ref must be a non-empty text")
            found.refs[name] = block["ref"].strip()
        if host is not None:
            if not label and name != "proxy":
                raise DescriptionError(f"{where}: {name} has no host of its own")
            found.names[label or DASHBOARD_LABEL] = host
        if "git" in block:
            if block["git"] not in WF_GIT_MODES:
                raise DescriptionError(
                    f"{where}.git must be one of {', '.join(WF_GIT_MODES)}: {block['git']!r}"
                )
            found.wf_git = block["git"]
        _block_settings(path, name, block.get("settings"), found)
        (found.external if is_external else found.services).append(name)
    if not found.services:
        raise DescriptionError(f"{path}: services: no local service")
    return found


def _block_settings(path: Path, service: str, raw: Any, found: _Blocks) -> None:
    """settings: the variables ifdd_<service>_<key>, written without that prefix."""
    where = f"services.{service}.settings"
    if raw is None:
        return
    if not isinstance(raw, dict):
        raise DescriptionError(f"{path}: {where} must be a mapping")
    for key, value in raw.items():
        place = f"{where}.{key}"
        if key == "host":
            raise DescriptionError(f"{path}: {place}: write services.{service}.host")
        if str(key).startswith("ifdd_"):
            raise DescriptionError(f"{path}: {place}: write the name without {prefix(service)}")
        variable = f"{prefix(service)}{key}"
        if owner(variable) != service:
            other = owner(variable)
            short = variable.removeprefix(prefix(other))
            raise DescriptionError(f"{path}: {place}: write services.{other}.settings.{short}")
        found.settings[variable] = _value(path, place, value)
        found.places[variable] = place


def _files(path: Path, raw: Any, services: list[str]) -> list[tuple[str, str]]:
    """files: a list of {from, to}; from relative to the description, to below a local service."""
    if raw is None:
        return []
    if not isinstance(raw, list):
        raise DescriptionError(f"{path}: files must be a list of {{from: …, to: …}}")
    files = []
    for number, entry in enumerate(raw, start=1):
        where = f"{path}: files, entry {number}"
        if not isinstance(entry, dict) or set(entry) != {"from", "to"}:
            raise DescriptionError(f"{where}: expected exactly the keys from and to")
        source, target = entry["from"], entry["to"]
        if not all(isinstance(value, str) and value.strip() for value in (source, target)):
            raise DescriptionError(f"{where}: from and to must be non-empty texts")
        if not (path.parent / source).is_file():
            raise DescriptionError(f"{where}: from: file not found: {source}")
        parts = PurePosixPath(target).parts
        if (
            target != target.strip()
            or "\\" in target
            or PurePosixPath(target).is_absolute()
            or len(parts) < 2
            or any(part in ("..", ".") for part in parts)
            or str(PurePosixPath(*parts)) != target
        ):
            raise DescriptionError(
                f"{where}: to must be <service>/<path inside the instance>: {target!r}"
            )
        if parts[0] not in services:
            raise DescriptionError(
                f"{where}: to: {parts[0]!r} is not a local service of this installation"
            )
        if ".git" in parts[1:] or (len(parts) == 2 and parts[-1] in _FORBIDDEN_TARGETS):
            raise DescriptionError(f"{where}: to: {target} is written by create, cruft or Git")
        files.append((target, source))
    targets = [target for target, _ in files]
    if len(set(targets)) != len(targets):
        raise DescriptionError(f"{path}: files: a target appears twice")
    return files


def realm_files(files: tuple[tuple[str, str], ...] | list[tuple[str, str]]) -> list[str]:
    """The targets of files: that build_realm.py reads (keycloak/realm/values_*.toml)."""
    return [
        target
        for target, _ in files
        if fnmatch.fnmatchcase(target, REALM_VALUES) and target.count("/") == 2
    ]


def _check_realm_files(path, files, services, realm, extra) -> None:
    """With a local Keycloak: one values file per further realm, and none for another realm."""
    if "keycloak" not in services:
        return
    sources = dict(files)
    found: dict[str, str] = {}
    for target in realm_files(files):
        source = path.parent / sources[target]
        try:
            name = tomllib.loads(source.read_text(encoding="utf-8"))["realm"]["name"]
        except (OSError, UnicodeDecodeError, tomllib.TOMLDecodeError, KeyError, TypeError) as error:
            raise DescriptionError(
                f"{path}: files: {sources[target]}: no realm name ([realm] name): {error}"
            ) from None
        if not isinstance(name, str) or name not in extra:
            where = "the realm of the installation" if name == realm else "not in extra_realms"
            raise DescriptionError(
                f"{path}: files: {sources[target]} is for realm {name!r}, {where}; "
                "values files are for the further realms (extra_realms) only"
            )
        if name in found:
            raise DescriptionError(
                f"{path}: files: realm {name!r} has two values files "
                f"({found[name]}, {sources[target]})"
            )
        found[name] = sources[target]
    missing = [name for name in extra if name not in found]
    if missing:
        raise DescriptionError(
            f"{path}: extra_realms {', '.join(missing)} without a values file: add to files "
            "{from: <file>, to: keycloak/realm/values_<name>.toml}; Keycloak creates a realm "
            "only from its import file"
        )


def _check_hosts(path, services, external, names, suffix, wf_git) -> None:
    """Without hosts.suffix every service with a host needs a host in its block."""
    if not names or suffix:
        return
    missing = [
        name
        for name, service in CATALOGUE.items()
        if name in [*services, *external] and service.host and service.host not in names
    ]
    if "wf" in services and wf_git == "local" and GIT_LABEL not in names:
        missing.append("git")
    if missing:
        raise DescriptionError(
            f"{path}: no host for {', '.join(missing)}: give each a host in its block "
            "or set hosts.suffix"
        )


def _check_dependencies(path, services, external) -> None:
    present = {*services, *external}
    if "proxy" not in services and any(CATALOGUE[service].host for service in services):
        raise DescriptionError(
            f"{path}: services: proxy is missing; without it no service can be reached"
        )
    for service in services:
        lacking = [d for d in CATALOGUE[service].needs if d not in present]
        if lacking:
            raise DescriptionError(
                f"{path}: {service} needs {', '.join(lacking)}: add it as a local service "
                "or as external: true"
            )
        not_local = [d for d in CATALOGUE[service].needs_local if d not in services]
        if not_local:
            raise DescriptionError(
                f"{path}: {service} needs {', '.join(not_local)} on the same server"
            )


def _is_domain(name: str) -> bool:
    labels = name.split(".")
    return len(labels) >= 2 and all(_LABEL.fullmatch(label) for label in labels)


def _value(path: Path, place: str, value: Any) -> str:
    if isinstance(value, bool):
        raise DescriptionError(f'{path}: {place}: write yes/no values in quotes, e.g. "y"')
    if isinstance(value, int | float):
        return str(value)
    if isinstance(value, str):
        return value
    raise DescriptionError(f"{path}: {place}: expected a text or a number")
