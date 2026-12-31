"""What ifdd-meta knows about the templates (data, not configuration).

One entry per service in ``data/services.yaml``; here are its form and the
names that belong to no single service.
"""

from __future__ import annotations

from dataclasses import dataclass, fields
from importlib.resources import files

import yaml


@dataclass(frozen=True)
class ClientSecret:
    variable: str  # in keycloak/.env
    kind: str  # file | new-file | env | kestra
    path: str  # in the instance
    name: str = ""  # variable there (env, kestra)


@dataclass(frozen=True)
class CaSetting:
    path: str
    variable: str


@dataclass(frozen=True)
class Wheel:
    package: str
    pattern: str


@dataclass(frozen=True)
class Service:
    """One entry of ``data/services.yaml``; the keys are explained there."""

    skip: tuple[str, ...]
    host: str | None = None
    needs: tuple[str, ...] = ()
    uses: tuple[str, ...] = ()
    needs_local: tuple[str, ...] = ()
    trusts_ca: bool = False
    build_ca: bool = False
    ca_setting: CaSetting | None = None
    pull_only: bool = False
    port_443_only: bool = False
    refuses_root: bool = False
    persist: tuple[str, ...] = ()
    persist_volumes: tuple[str, ...] = ()
    client_secret: ClientSecret | None = None
    wheel: Wheel | None = None


_NESTED = {"ca_setting": CaSetting, "client_secret": ClientSecret, "wheel": Wheel}


def _load() -> dict[str, Service]:
    """An unknown or missing key is a TypeError at import: the data is part of the code."""
    text = files("ifdd_meta").joinpath("data/services.yaml").read_text(encoding="utf-8")
    catalogue = {}
    for name, entry in yaml.safe_load(text).items():
        values = {
            key: _NESTED[key](**value)
            if key in _NESTED
            else tuple(value)
            if isinstance(value, list)
            else value
            for key, value in entry.items()
        }
        catalogue[name] = Service(**values)
    return catalogue


#: Service name -> its entry, in the order of the file.
CATALOGUE = _load()
#: All services in that order.
SERVICES = tuple(CATALOGUE)


def having(key: str) -> tuple[str, ...]:
    """The services whose entry has this key set, in the order of the catalogue."""
    if key not in {field.name for field in fields(Service)}:
        raise KeyError(key)
    return tuple(name for name, service in CATALOGUE.items() if getattr(service, key))


def prefix(service: str) -> str:
    """What the names of the variables of a service start with."""
    return f"ifdd_{service.replace('-', '_')}_"


def owner(variable: str) -> str | None:
    """The service a variable is named after: ifdd_ts_api_path belongs to ts-api, not to ts."""
    matching = [service for service in SERVICES if variable.startswith(prefix(service))]
    return max(matching, key=len, default=None)


#: Version variables come from the template, never from the variables file (rule B.3).
VERSION_VARIABLES = frozenset(
    {
        "ifdd_be_version",
        "ifdd_be_core_version",
        "ifdd_ui_version",
        "ifdd_ct_version",
        "ifdd_ts_api_version",
        "ifdd_ts_core_version",
    }
)

#: Host label of the Traefik dashboard; no network alias, and a DNS record (hosts.txt)
#: only when the proxy block names its host.
DASHBOARD_LABEL = "proxy"
#: Host label of the local Git server for the wf flows (setting wf_git: local).
GIT_LABEL = "git"
#: User and repository of the wf flows on the local Git server.
GIT_USER = "kestra"
GIT_REPOSITORY = "flows"

#: Endings of variable names that would hold a secret; none may be a template variable.
SECRET_ENDINGS = ("_secret", "_password", "_token")

#: Keycloak client of the lab hub, set by compile when lab is among the services.
LAB_CLIENT_ID = "ifdd-lab"

#: Client secrets that 'ifdd-meta keycloak secrets' passes to the server of another
#: realm: those the services take (client_secret) and those the integration tests use.
#: Never the user admin: its manage-users can grant every realm role.
KEYCLOAK_EXPORTS = (
    *(CATALOGUE[name].client_secret.variable for name in having("client_secret")),
    "IFDD_KEYCLOAK_TSINGEST_CLIENT_SECRET",
)
#: File names of the CA certificates in certs/ of the CA users: the local CA, the
#: bundle of all for settings that take one file (ca_setting), the extra ones.
CA_BUNDLE = "ca-bundle.crt"
EXTRA_CA_PREFIX = "extra-"
