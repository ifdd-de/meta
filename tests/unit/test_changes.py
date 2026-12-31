"""An installation whose description changes: services come and go, values change."""

import json
import subprocess

import pytest
from typer.testing import CliRunner

from ifdd_meta import create, services, update
from ifdd_meta.cli import app
from ifdd_meta.runner import Run
from ifdd_meta.settings import load

GIT = ["git", "-c", "user.name=Test", "-c", "user.email=test@example.org"]

#: Like the script of the template: refuses to overwrite, reuses the CA that is there.
CERTS = """#!/bin/sh
set -e
mkdir -p certs
if [ -e certs/proxy.crt ] || [ -e certs/proxy.key ]; then echo exists >&2; exit 1; fi
[ -e certs/ca.crt ] || echo "CA $$" > certs/ca.crt
san=$(echo "{{ cookiecutter.ifdd_proxy_internal_hosts }}" | sed 's/^/DNS:/; s/,/,DNS:/g')
openssl req -x509 -newkey rsa:2048 -nodes -days 2 -subj /CN=proxy -addext "subjectAltName=$san" \\
  -keyout certs/proxy.key -out certs/proxy.crt 2>/dev/null
"""
CHOICE = ["info", "debug"]
TEMPLATES = {
    "proxy": (
        {"ifdd_proxy_internal_hosts": "id", "ifdd_proxy_network": "proxy-net"},
        {
            "adm_01_certs.sh": CERTS,
            "compose.yml": "{{ cookiecutter.ifdd_proxy_internal_hosts }}\n",
            "secrets/oauth2_proxy_client_secret": "",
        },
    ),
    "keycloak": (
        {},
        {
            ".env": "IFDD_KEYCLOAK_PROXY_CLIENT_SECRET=p\nIFDD_KEYCLOAK_CT_CLIENT_SECRET=c\n",
            "docker-compose-production.yml": "services: {}\n",
        },
    ),
    "schema": ({}, {}),
    "ct": (
        {"ifdd_ct_log_level": CHOICE},
        {
            "certs/README.md": "x",
            ".env": "IFDD_CT_OIDC_CLIENT_SECRET=\n",
            "level": "{{ cookiecutter.ifdd_ct_log_level }}\n",
        },
    ),
    "lab": ({}, {"certs/README.md": "x"}),
}


@pytest.fixture(scope="module")
def templates(tmp_path_factory):
    root = tmp_path_factory.mktemp("templates")
    for service, (variables, files) in TEMPLATES.items():
        repo, name = root / service, f"ifdd_{service}_prj"
        body = repo / f"{{{{cookiecutter.{name}_slug}}}}"
        slug = f"{{{{ cookiecutter.{name}_name.lower() }}}}"
        context = {f"{name}_name": service.title(), f"{name}_slug": slug, **variables}
        for path, text in {".gitignore": ".env\nsecrets/*\ncerts/*\n", **files}.items():
            (body / path).parent.mkdir(parents=True, exist_ok=True)
            (body / path).write_text(text)
            if path.endswith(".sh"):
                (body / path).chmod(0o755)
        (repo / "cookiecutter.json").write_text(json.dumps(context))
        for argv in (["init", "-q", "-b", "main"], ["add", "--force", "."],
                     ["commit", "-q", "-m", "v1"], ["tag", "v1"]):  # fmt: skip
            subprocess.run([*GIT, *argv], cwd=repo, check=True)
    return root


@pytest.fixture(autouse=True)
def git_identity(tmp_path_factory, monkeypatch):
    config = tmp_path_factory.mktemp("git") / "config"
    config.write_text("[user]\n\tname = Test\n\temail = test@example.org\n")
    monkeypatch.setenv("GIT_CONFIG_GLOBAL", str(config))
    monkeypatch.setenv("GIT_CONFIG_NOSYSTEM", "1")


@pytest.fixture
def describe(tmp_path, templates):
    """Writes the settings and the variables as compile does (slugs unresolved, whole choices)."""

    def describe(*names, directory=tmp_path / "here", **values):
        context = {
            "ifdd_proxy_internal_hosts": "id",
            "ifdd_proxy_network": "proxy-net",
            "ifdd_proxy_default_cert_file": "proxy.crt",
            "ifdd_proxy_default_key_file": "proxy.key",
            "ifdd_ct_log_level": CHOICE,
            **{
                f"ifdd_{name}_prj_slug": f"{{{{ cookiecutter.ifdd_{name}_prj_name.lower() }}}}"
                for name in TEMPLATES
            },
            **values,
        }
        directory.mkdir(exist_ok=True)
        (directory / "vars.yaml").write_text(json.dumps({"default_context": context}))
        (directory / "ifdd-meta.yaml").write_text(
            f"variables: vars.yaml\nservices: [{', '.join(names)}]\n"
            f"templates: {{source: {templates}, ref: v1}}\n"
        )
        return load(cwd=directory, environ={})

    return describe


def call(function, settings, *args, **kwargs):
    lines = []
    function(settings, Run(settings["workdir"] / "logs", "x", lines.append), *args, **kwargs)
    return lines


def make(settings):
    return call(create.create, settings, is_root=lambda: False)


def files(settings, service) -> dict[str, str]:
    path = settings["workdir"] / service
    names = subprocess.run(["git", "ls-files"], cwd=path, capture_output=True, text=True)
    return {name: (path / name).read_text() for name in names.stdout.split()}


def test_a_new_service_reaches_the_installation_like_a_fresh_one(describe, tmp_path):
    settings = describe("proxy", "keycloak")
    make(settings)
    certs = settings["workdir"] / "proxy" / "certs"
    ca, certificate = (certs / "ca.crt").read_text(), (certs / "proxy.crt").read_text()
    (settings["workdir"] / "keycloak" / "mine").write_text("x")

    wanted = {"ifdd_proxy_internal_hosts": "id,schema"}
    settings = describe("proxy", "keycloak", "schema", "ct", **wanted)
    lines = call(update.check, settings)
    assert "==> proxy: would update at v1: ifdd_proxy_internal_hosts" in lines
    assert "==> keycloak: up to date (v1)" in lines
    assert "==> schema: no instance yet; 'ifdd-meta create' makes it" in lines
    assert "==> proxy: would sign a new certificate, for schema" in lines

    lines = make(settings)
    assert [line for line in lines if "Creating" in line] == [
        "==> Creating schema (v1)",
        "==> Creating ct (v1)",
    ]
    assert any("Now run 'ifdd-meta update'" in line for line in lines)
    assert (settings["workdir"] / "keycloak" / "mine").read_text() == "x"
    assert "SECRET=c" in (settings["workdir"] / "ct" / ".env").read_text()
    (settings["workdir"] / "keycloak" / "mine").unlink()

    call(update.update, settings)
    assert (certs / "ca.crt").read_text() == ca == (certs / "../../ct/certs/ca.crt").read_text()
    assert (certs / "proxy.crt").read_text() != certificate
    assert not list(certs.glob(".old-*"))
    fresh = describe("proxy", "keycloak", "schema", "ct", directory=tmp_path / "fresh", **wanted)
    make(fresh)
    for service in ("proxy", "keycloak", "schema", "ct"):
        assert files(settings, service) == files(fresh, service)
    # nothing left to do, for update and for create
    settings = describe("proxy", "keycloak", "schema", "ct", **wanted)
    lines = call(update.check, settings)
    assert lines == [f"==> {s}: up to date (v1)" for s in ("proxy", "keycloak", "schema", "ct")]
    assert make(settings) == ["==> Every instance exists; 'ifdd-meta update' takes changes to them"]


def test_a_changed_choice_is_a_changed_value(describe):
    make(describe("proxy", "keycloak", "ct"))
    settings = describe("proxy", "keycloak", "ct", ifdd_ct_log_level=["debug", "info"])
    call(update.update, settings)
    assert files(settings, "ct")["level"] == "debug\n"
    log = subprocess.run(
        ["git", "log", "-1", "--format=%s"], cwd=settings["workdir"] / "ct",
        capture_output=True, text=True,
    )  # fmt: skip
    assert log.stdout == "Update ct values: at v1: ifdd_ct_log_level\n"


@pytest.mark.parametrize(
    ("name", "old", "new"),
    [("ifdd_proxy_prj_slug", "proxy", "south-proxy"), ("ifdd_proxy_network", "proxy-net", "n")],
)
@pytest.mark.parametrize("command", [update.check, update.update])
def test_slugs_and_networks_stay(describe, name, old, new, command):
    make(describe("proxy", "keycloak"))
    settings = describe("proxy", "keycloak", **{name: new, "ifdd_proxy_internal_hosts": "id,a"})
    with pytest.raises(update.UpdateError, match=f"proxy: {name} was '{old}'; an instance keeps"):
        call(command, settings)
    assert files(settings, "proxy")["compose.yml"] == "id\n"


def test_a_failing_script_leaves_the_old_certificate(describe):
    settings = describe("proxy", "keycloak")
    make(settings)
    proxy = settings["workdir"] / "proxy"
    before = {path.name: path.read_text() for path in (proxy / "certs").iterdir()}
    script = proxy / "adm_01_certs.sh"
    old = script.read_text().replace("set -e\n", "set -e\n[ ! -e certs/ca.crt ] || exit 1\n", 1)
    script.write_text(old)  # refuses with a CA, as before template release 26.12.14
    subprocess.run([*GIT, "commit", "-q", "-am", "old script"], cwd=proxy, check=True)
    settings = describe("proxy", "keycloak", ifdd_proxy_internal_hosts="id,schema")
    with pytest.raises(update.UpdateError, match="the old one is back"):
        call(update.update, settings)
    assert {path.name: path.read_text() for path in (proxy / "certs").iterdir()} == before


def test_a_half_made_instance_stops_create(describe):
    settings = describe("proxy", "keycloak")
    make(settings)
    subprocess.run(["rm", "-rf", str(settings["workdir"] / "keycloak" / ".git")], check=True)
    with pytest.raises(create.CreateError, match="no Git repository in .*keycloak"):
        make(describe("proxy", "keycloak", "schema"))
    assert not (settings["workdir"] / "schema").exists()


def test_a_client_the_realm_does_not_have_stops_create_first(describe):
    settings = describe("proxy", "keycloak")
    make(settings)
    with pytest.raises(create.CreateError, match="lab: variable IFDD_KEYCLOAK_LAB_CLIENT_SECRET"):
        make(describe("proxy", "keycloak", "lab"))
    assert not (settings["workdir"] / "lab").exists()


def test_a_removed_service_is_reported_and_can_be_stopped(describe, monkeypatch, tmp_path):
    make(describe("proxy", "keycloak", "schema"))
    settings = describe("proxy", "schema")
    note = "keycloak: no longer in the description; stop it with 'ifdd-meta down --only keycloak'"
    assert any(note in line for line in call(update.check, settings))
    assert any(note in line for line in call(update.update, settings))
    monkeypatch.setattr(services, "status", lambda *_: [("proxy", "proxy-1", "running", "")])
    result = CliRunner().invoke(
        app, ["--settings", str(tmp_path / "here" / "ifdd-meta.yaml"), "status"]
    )
    assert note in result.output and result.exit_code == 0

    calls = []
    monkeypatch.setattr(
        Run, "command", lambda self, argv, cwd, **_: calls.append((cwd.name, argv[-2]))
    )
    call(services.down, settings, only=["keycloak"])
    assert calls == [("keycloak", "down")]
    assert (settings["workdir"] / "keycloak").is_dir()
    with pytest.raises(create.CreateError, match="not among the services"):
        call(services.up, settings, only=["keycloak"])


def test_purge_takes_removed_services_along(describe, monkeypatch):
    make(describe("proxy", "keycloak", "schema"))
    settings = describe("proxy", "schema")
    monkeypatch.setattr(services, "_docker_ok", lambda argv: False)
    monkeypatch.setattr(Run, "command", lambda self, argv, cwd, **_: None)
    call(services.down, settings, purge=True)
    assert sorted(p.name for p in settings["workdir"].iterdir()) == ["logs"]
