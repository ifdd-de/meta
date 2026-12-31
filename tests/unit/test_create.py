"""create against small fake templates, with the real cruft."""

import base64
import json
import os
import subprocess
from pathlib import Path

import pytest

from ifdd_meta import create
from ifdd_meta.catalogue import CATALOGUE
from ifdd_meta.runner import Run, StepError
from ifdd_meta.settings import SERVICES, load

GIT = ["git", "-c", "user.name=Test", "-c", "user.email=test@example.org"]
DIRECTORY = {"be": "backend", "ui": "frontend", "ts": "time-series", "ts-api": "time-series-api"}

# Files of the fake instances: what create reads or writes.
FILES = {
    "proxy": {
        "adm_01_certs.sh": "#!/bin/sh\nset -e\nmkdir -p certs\necho CA > certs/ca.crt\n",
        "secrets/oauth2_proxy_client_secret": "",
    },
    "keycloak": {
        ".env": "IFDD_KEYCLOAK_PROXY_CLIENT_SECRET=proxy1\nIFDD_KEYCLOAK_TS_CLIENT_SECRET=ts1\n"
        "IFDD_KEYCLOAK_CT_CLIENT_SECRET=ct1\nIFDD_KEYCLOAK_API_CLIENT_SECRET=api1\n"
        "IFDD_KEYCLOAK_LAB_CLIENT_SECRET=lab1\n",
        # Like the template's script: one import file per values file, named after the realm.
        "realm/build_realm.py": "import pathlib, sys, tomllib\n"
        "assert sys.argv[1] == '--values', sys.argv\n"
        "for name in sys.argv[2:]:\n"
        "    realm = tomllib.loads(pathlib.Path(name).read_text())['realm']['name']\n"
        "    pathlib.Path(f'realm/import/{realm}-realm.json').write_text('{}')\n",
        "realm/import/.gitkeep": "",
        "themes/ifdd/login/resources/css/ifdd.css": "/* template */\n",
    },
    "be": {"certs/README.md": "x"},
    "ct": {
        "certs/README.md": "x",
        ".env": "IFDD_CT_OIDC_CLIENT_SECRET=\nIFDD_CT_CA_BUNDLE=/certs/ca.crt\n",
    },
    "ts": {"certs/README.md": "x", "secrets/oidc_client_secret": ""},
    "ts-api": {"certs/README.md": "x"},
    "wf": {"certs/README.md": "x", "secrets/kestra.env": "SECRET_IFDD_API_CLIENT_SECRET=\n"},
    "lab": {"certs/README.md": "x", "secrets/README.md": "x"},
}


#: Like the templates: secrets, generated configuration and certificates stay out of Git.
GITIGNORE = ".env\nsecrets/*\n!secrets/.gitkeep\ncerts/*\n!certs/README.md\nbackups/\n"


def make_template(root: Path, service: str, gitignore: str = GITIGNORE) -> None:
    key = service.replace("-", "_")
    repo = root / service
    body = repo / f"{{{{cookiecutter.ifdd_{key}_prj_slug}}}}"
    body.mkdir(parents=True)
    (repo / "cookiecutter.json").write_text(
        json.dumps(
            {
                f"ifdd_{key}_prj_name": DIRECTORY.get(service, service),
                f"ifdd_{key}_prj_slug": f"{{{{ cookiecutter.ifdd_{key}_prj_name }}}}",
            }
        )
    )
    (body / "README.md").write_text(service)
    if gitignore:
        (body / ".gitignore").write_text(gitignore)
    for name, text in FILES.get(service, {}).items():
        path = body / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text)
        if name.endswith(".sh"):
            path.chmod(0o755)
    subprocess.run([*GIT, "init", "-q", "-b", "main", str(repo)], check=True)
    subprocess.run([*GIT, "-C", str(repo), "add", "--force", "."], check=True)
    subprocess.run([*GIT, "-C", str(repo), "commit", "-q", "-m", "init"], check=True)
    subprocess.run([*GIT, "-C", str(repo), "tag", "v1"], check=True)


@pytest.fixture(autouse=True)
def git_identity(tmp_path_factory, monkeypatch):
    """A global Git configuration with name and e-mail, as on the operator's machine."""
    config = tmp_path_factory.mktemp("git") / "config"
    config.write_text("[user]\n\tname = Test\n\temail = test@example.org\n")
    monkeypatch.setenv("GIT_CONFIG_GLOBAL", str(config))
    monkeypatch.setenv("GIT_CONFIG_NOSYSTEM", "1")
    return config


def git(path: Path, *argv: str) -> str:
    return subprocess.run(
        ["git", *argv], cwd=path, capture_output=True, text=True, check=True
    ).stdout


@pytest.fixture(scope="module")
def templates(tmp_path_factory) -> Path:
    root = tmp_path_factory.mktemp("templates")
    for service in SERVICES:
        make_template(root, service)
    return root


def settings_for(tmp_path, templates, text=""):
    (tmp_path / "vars.yaml").write_text("default_context: {}\n")
    (tmp_path / "ifdd-meta.yaml").write_text(
        f"variables: vars.yaml\ntemplates:\n  source: {templates}\n  ref: v1\n{text}"
    )
    return load(cwd=tmp_path, environ={})


def run_create(settings, only=None, is_root=lambda: False):
    lines = []
    run = Run(settings["workdir"] / "logs", "create", lines.append)
    state = create.create(settings, run, only, is_root=is_root)
    return state, lines


def test_create_everything(tmp_path, templates):
    # lab only on request (OPTIONAL_SERVICES): named here to create every service.
    settings = settings_for(tmp_path, templates, f"services: [{', '.join(SERVICES)}]\n")
    state, lines = run_create(settings)
    work = settings["workdir"]

    assert state == {s: DIRECTORY.get(s, s) for s in SERVICES}
    assert json.loads((work / ".ifdd-meta" / "instances.json").read_text()) == state
    for service, directory in state.items():
        cruft = json.loads((work / directory / ".cruft.json").read_text())
        assert cruft["skip"] == list(CATALOGUE[service].skip)
        assert cruft["checkout"] == "v1"
    # local CA in every service that calls others through the proxy
    for directory in ("backend", "ct", "time-series", "time-series-api", "wf", "lab"):
        assert (work / directory / "certs" / "ca.crt").read_text() == "CA\n"
    assert not (work / "frontend" / "certs").exists()
    # client secrets
    assert (work / "proxy/secrets/oauth2_proxy_client_secret").read_text() == "proxy1"
    assert (work / "time-series/secrets/oidc_client_secret").read_text() == "ts1"
    assert "IFDD_CT_OIDC_CLIENT_SECRET=ct1" in (work / "ct/.env").read_text()
    lab_secret = work / "lab/secrets/oidc_client_secret"
    assert lab_secret.read_text() == "lab1"
    assert oct(lab_secret.stat().st_mode & 0o777) == "0o600"
    kestra = (work / "wf/secrets/kestra.env").read_text().strip().split("=", 1)[1]
    assert base64.b64decode(kestra).decode() == "api1"
    assert lines[0] == "==> Creating proxy (v1)"
    assert not any("proxy1" in line or "api1" in line or "lab1" in line for line in lines)
    # every instance is a local Git repository: one commit, clean, no remote
    for service, directory in state.items():
        path = work / directory
        assert git(path, "log", "--format=%an <%ae>|%s").splitlines() == [
            f"Test <test@example.org>|Create {service} from its template at v1"
        ]
        assert git(path, "status", "--porcelain") == ""
        assert git(path, "remote") == ""
        tracked = git(path, "ls-files").splitlines()
        assert ".cruft.json" in tracked
        assert not [name for name in tracked if create.secret_like(name)]
    assert ".env" not in git(work / "keycloak", "ls-files").splitlines()
    # without ca_certs oauth2-proxy keeps the local CA (ca.crt): no bundle
    assert not (work / "proxy" / "certs" / "ca-bundle.crt").exists()


def test_existing_instances_are_never_overwritten(tmp_path, templates):
    settings = settings_for(tmp_path, templates, "services: [be]\n")
    run_create(settings)
    (settings["workdir"] / "backend" / "README.md").write_text("mine")
    with pytest.raises(create.CreateError, match="instances exist already: be"):
        run_create(settings)
    assert (settings["workdir"] / "backend" / "README.md").read_text() == "mine"


def test_only_and_unknown_service(tmp_path, templates):
    settings = settings_for(tmp_path, templates, "services: [proxy, be, ui]\n")
    state, _ = run_create(settings, only=["ui"])
    assert state == {"ui": "frontend"}
    with pytest.raises(create.CreateError, match="not among the services"):
        run_create(settings, only=["wf"])


def test_root_is_refused_for_keycloak_and_ts(tmp_path, templates):
    settings = settings_for(tmp_path, templates, "services: [keycloak, be]\n")
    with pytest.raises(create.CreateError, match="run as a normal user"):
        run_create(settings, is_root=lambda: True)
    state, _ = run_create(settings, only=["be"], is_root=lambda: True)
    assert state == {"be": "backend"}


def test_lets_encrypt_creates_no_local_ca(tmp_path, templates):
    settings = settings_for(tmp_path, templates, "tls: letsencrypt\nservices: [proxy, be]\n")
    _, lines = run_create(settings)
    assert not (settings["workdir"] / "proxy" / "certs").exists()
    assert not any("local CA" in line for line in lines)


def test_lets_encrypt_empties_the_ca_file_of_ct(tmp_path, templates):
    # The template points ct at /certs/ca.crt; without a local CA that file is missing
    # and every HTTPS call of ct fails (found on the demo server).
    settings = settings_for(tmp_path, templates, "tls: letsencrypt\nservices: [proxy, ct]\n")
    _, lines = run_create(settings)
    env = (settings["workdir"] / "ct" / ".env").read_text()
    assert "IFDD_CT_CA_BUNDLE=\n" in env
    assert "IFDD_CT_OIDC_CLIENT_SECRET=\n" in env
    assert any("IFDD_CT_CA_BUNDLE emptied" in line for line in lines)


def test_local_ca_keeps_the_ca_file_of_ct(tmp_path, templates):
    settings = settings_for(tmp_path, templates, "services: [proxy, ct]\n")
    run_create(settings)
    work = settings["workdir"]
    assert "IFDD_CT_CA_BUNDLE=/certs/ca.crt\n" in (work / "ct" / ".env").read_text()
    assert (work / "ct" / "certs" / "ca.crt").is_file()


def test_own_certificates_are_left_to_the_operator(tmp_path, templates):
    settings = settings_for(tmp_path, templates, "tls: own\nservices: [proxy, be]\n")
    _, lines = run_create(settings)
    assert not (settings["workdir"] / "backend" / "certs" / "ca.crt").exists()
    assert any("TLS mode own" in line for line in lines)


def test_wheels_are_copied(tmp_path, templates):
    dist = tmp_path / "dist"
    dist.mkdir()
    (dist / "ifdd_be_core-26.11.1-py3-none-any.whl").write_text("wheel")
    settings = settings_for(tmp_path, templates, "services: [be]\nwheels:\n  be-core: dist\n")
    run_create(settings)
    assert (settings["workdir"] / "backend/wheels/ifdd_be_core-26.11.1-py3-none-any.whl").is_file()


def test_missing_wheel_is_an_error(tmp_path, templates):
    (tmp_path / "dist").mkdir()
    settings = settings_for(tmp_path, templates, "services: [be]\nwheels:\n  be-core: dist\n")
    with pytest.raises(create.CreateError, match="no ifdd_be_core-"):
        run_create(settings)


def test_a_failing_template_stops_with_the_log(tmp_path, templates):
    settings_for(tmp_path, templates, "services: [be]\n")
    settings = load(cwd=tmp_path, environ={"IFDD_META_TEMPLATES_REF": "v9"})
    with pytest.raises(StepError, match="failed with exit code") as error:
        run_create(settings)
    assert "last lines of" in str(error.value)


def test_without_a_git_identity_nothing_is_created(tmp_path, templates, git_identity):
    git_identity.write_text("")
    settings = settings_for(tmp_path, templates, "services: [be]\n")
    with pytest.raises(create.CreateError, match="git config --global user.name"):
        run_create(settings)
    assert not (settings["workdir"] / "backend").exists()


def test_a_secret_the_gitignore_misses_is_not_committed(tmp_path):
    root = tmp_path / "templates"
    make_template(root, "keycloak", gitignore="")
    settings = settings_for(tmp_path, root, "services: [keycloak]\n")
    with pytest.raises(
        create.CreateError, match=r"keycloak: .*would let these files into Git: \.env"
    ):
        run_create(settings)
    assert not (settings["workdir"] / "keycloak" / ".git").exists()


@pytest.mark.parametrize(
    ("path", "secret"),
    [
        (".env", True),
        ("sub/.env", True),
        ("secrets/oidc_client_secret", True),
        ("secrets/kestra.env", True),
        ("certs/ca.key", True),
        ("letsencrypt/acme.json", True),
        ("secrets/dashboard.htpasswd", True),
        ("secrets/README.md", False),
        ("secrets/.gitkeep", False),
        ("secrets/kestra.env.dist", False),
        ("dotenv.dist", False),
        ("certs/README.md", False),
        ("realm/import/ifdd-realm.json", False),
    ],
)
def test_secret_like_paths(path, secret):
    assert create.secret_like(path) is secret


def extra_certs(tmp_path):
    (tmp_path / "corp").mkdir()
    for name in ("root", "proxy-ca"):
        (tmp_path / "corp" / f"{name}.crt").write_text(f"-----{name}-----\n")
    return "ca_certs: [corp/root.crt, corp/proxy-ca.crt]\n"


def test_ca_certs_go_to_every_ca_user_and_into_one_bundle_for_ct(tmp_path, templates):
    settings = settings_for(
        tmp_path, templates, "services: [proxy, be, ct]\n" + extra_certs(tmp_path)
    )
    _, lines = run_create(settings)
    work = settings["workdir"]
    for service in ("be", "ct"):
        certs = work / ("backend" if service == "be" else service) / "certs"
        assert (certs / "extra-root.crt").read_text() == "-----root-----\n"
        assert (certs / "extra-proxy-ca.crt").is_file()
    bundle = (work / "ct" / "certs" / "ca-bundle.crt").read_text()
    local = (work / "proxy" / "certs" / "ca.crt").read_text()
    assert bundle.startswith(local.rstrip("\n") + "\n")
    assert bundle.endswith("-----root-----\n-----proxy-ca-----\n")
    assert "IFDD_CT_CA_BUNDLE=/certs/ca-bundle.crt\n" in (work / "ct" / ".env").read_text()
    assert any("CA certificates (2) -> be/certs/" in line for line in lines)
    # the same bundle for oauth2-proxy, which calls the realm (perhaps on another server)
    assert (work / "proxy" / "certs" / "ca-bundle.crt").read_text() == bundle


def test_ca_certs_with_lets_encrypt_keep_the_system_trust_of_ct(tmp_path, templates):
    text = "tls: letsencrypt\nservices: [proxy, ct]\n" + extra_certs(tmp_path)
    settings = settings_for(tmp_path, templates, text)
    run_create(settings)
    ct = settings["workdir"] / "ct"
    assert (ct / "certs" / "extra-root.crt").is_file()  # for the build behind a TLS proxy
    assert not (ct / "certs" / "ca-bundle.crt").exists()
    assert "IFDD_CT_CA_BUNDLE=\n" in (ct / ".env").read_text()
    # oauth2-proxy: ca_certs only, besides the system store (no local CA)
    proxy_bundle = settings["workdir"] / "proxy" / "certs" / "ca-bundle.crt"
    assert proxy_bundle.read_text() == "-----root-----\n-----proxy-ca-----\n"


def test_secrets_of_an_external_keycloak_come_from_the_file(tmp_path, templates):
    secrets = tmp_path / "keycloak-secrets.env"
    secrets.write_text(
        "IFDD_KEYCLOAK_CT_CLIENT_SECRET=from-prod\nIFDD_KEYCLOAK_PROXY_CLIENT_SECRET=p\n"
    )
    secrets.chmod(0o600)
    settings = settings_for(tmp_path, templates, "services: [proxy, ct]\nexternal: [keycloak]\n")
    _, lines = run_create(settings)
    assert (
        "IFDD_CT_OIDC_CLIENT_SECRET=from-prod\n"
        in (settings["workdir"] / "ct" / ".env").read_text()
    )
    assert any("Secret IFDD_KEYCLOAK_CT_CLIENT_SECRET -> ct/.env" in line for line in lines)


def test_secrets_file_of_an_external_keycloak_is_checked(tmp_path, templates):
    settings = settings_for(tmp_path, templates, "services: [proxy, ct]\nexternal: [keycloak]\n")
    with pytest.raises(create.CreateError, match="ifdd-meta keycloak secrets"):
        run_create(settings)
    secrets = tmp_path / "keycloak-secrets.env"
    secrets.write_text("IFDD_KEYCLOAK_CT_CLIENT_SECRET=x\n")
    secrets.chmod(0o644)
    other = tmp_path / "second"
    other.mkdir()
    (other / "keycloak-secrets.env").write_text("IFDD_KEYCLOAK_CT_CLIENT_SECRET=x\n")
    (other / "keycloak-secrets.env").chmod(0o644)
    settings = settings_for(other, templates, "services: [proxy, ct]\nexternal: [keycloak]\n")
    with pytest.raises(create.CreateError, match="owner only"):
        run_create(settings)


def private_files(tmp_path, reuse=False) -> str:
    if not reuse:
        (tmp_path / "private").mkdir()
        (tmp_path / "private" / "realm-dev.toml").write_text('[realm]\nname = "dev"\n')
        (tmp_path / "private" / "theme.css").write_text("/* own */\n")
    return (
        "files:\n"
        "  keycloak/realm/values_dev.toml: private/realm-dev.toml\n"
        "  keycloak/themes/ifdd/login/resources/css/ifdd.css: private/theme.css\n"
    )


def test_files_are_copied_kept_out_of_updates_and_build_the_realms(tmp_path, templates):
    settings = settings_for(
        tmp_path, templates, "services: [proxy, keycloak]\n" + private_files(tmp_path)
    )
    _, lines = run_create(settings)
    keycloak = settings["workdir"] / "keycloak"
    assert (keycloak / "realm/values_dev.toml").read_text() == '[realm]\nname = "dev"\n'
    assert (keycloak / "themes/ifdd/login/resources/css/ifdd.css").read_text() == "/* own */\n"
    cruft = json.loads((keycloak / ".cruft.json").read_text())
    assert cruft["skip"] == [
        *CATALOGUE["keycloak"].skip,
        "realm/values_dev.toml",
        "themes/ifdd/login/resources/css/ifdd.css",
    ]
    assert (keycloak / "realm/import/dev-realm.json").is_file()  # build_realm.py ran
    assert any("ifdd.css: replaces the template file" in line for line in lines)
    assert not any("values_dev.toml: replaces" in line for line in lines)
    # copied and generated files are part of the first commit
    assert git(keycloak, "status", "--porcelain") == ""
    tracked = git(keycloak, "ls-files").splitlines()
    assert {"realm/values_dev.toml", "realm/import/dev-realm.json"} <= set(tracked)
    proxy = json.loads((settings["workdir"] / "proxy" / ".cruft.json").read_text())
    assert proxy["skip"] == list(CATALOGUE["proxy"].skip)


def test_files_only_for_the_services_being_created(tmp_path, templates):
    settings = settings_for(
        tmp_path, templates, "services: [proxy, keycloak]\n" + private_files(tmp_path)
    )
    run_create(settings, only=["proxy"])
    assert not (settings["workdir"] / "keycloak").exists()


def test_files_with_a_missing_source_or_a_foreign_service(tmp_path, templates):
    settings = settings_for(
        tmp_path, templates, "services: [proxy]\nfiles:\n  proxy/x.txt: missing.txt\n"
    )
    with pytest.raises(create.CreateError, match="source not found"):
        run_create(settings)
    other = tmp_path / "other"
    other.mkdir()
    (other / "x.txt").write_text("x")
    settings = settings_for(other, templates, "services: [proxy]\nfiles:\n  be/x.txt: x.txt\n")
    with pytest.raises(create.CreateError, match="not <service>/<path> of a local service"):
        run_create(settings)


def test_ca_certs_with_own_certificates_give_oauth2_proxy_the_extras(tmp_path, templates):
    """TLS mode own: no local CA at create time; the bundle holds ca_certs."""
    settings = settings_for(
        tmp_path, templates, "tls: own\nservices: [proxy]\n" + extra_certs(tmp_path)
    )
    run_create(settings)
    bundle = settings["workdir"] / "proxy" / "certs" / "ca-bundle.crt"
    assert bundle.read_text() == "-----root-----\n-----proxy-ca-----\n"


def test_ca_certs_go_to_ui_for_its_build(tmp_path, templates):
    """npm in the ui build trusts certs/*.crt; behind a TLS-intercepting proxy it needs ca_certs."""
    settings = settings_for(tmp_path, templates, "services: [proxy, ui]\n" + extra_certs(tmp_path))
    _, lines = run_create(settings)
    certs = settings["workdir"] / "frontend" / "certs"
    assert (certs / "extra-root.crt").read_text() == "-----root-----\n"
    assert (certs / "extra-proxy-ca.crt").is_file()
    assert not (certs / "ca.crt").exists()  # the local CA only for services calling the proxy
    assert any("CA certificates (2) -> ui/certs/" in line for line in lines)


def test_own_certificates_with_ca_certs_do_not_ask_for_ca_files(tmp_path, templates):
    settings = settings_for(
        tmp_path, templates, "tls: own\nservices: [proxy, be]\n" + extra_certs(tmp_path)
    )
    _, lines = run_create(settings)
    message = next(line for line in lines if "TLS mode own" in line)
    assert "the CAs come from ca_certs" in message and "CA bundle into" not in message
    (tmp_path / "plain").mkdir()
    settings = settings_for(tmp_path / "plain", templates, "tls: own\nservices: [proxy, be]\n")
    _, lines = run_create(settings)
    assert any("CA bundle into certs/ of" in line for line in lines)


@pytest.fixture
def umask_0007():
    """The umask of the operating user on the stages."""
    before = os.umask(0o007)
    yield
    os.umask(before)


def test_copies_are_readable_for_other_users_whatever_the_umask(tmp_path, templates, umask_0007):
    """files: and ca_certs are read by containers of other users (Keycloak, Grafana)."""
    private_files(tmp_path)
    (tmp_path / "private" / "token").write_text("t")
    (tmp_path / "private" / "theme.css").chmod(0o600)  # as written with umask 0077
    text = (
        "services: [proxy, keycloak, be]\n"
        + private_files(tmp_path, reuse=True)
        + "  keycloak/secrets/token: private/token\n"
        + extra_certs(tmp_path)
    )
    settings = settings_for(tmp_path, templates, text)
    run_create(settings)
    work = settings["workdir"]

    def mode(path):
        return oct(path.stat().st_mode & 0o777)

    assert mode(work / "keycloak/themes/ifdd/login/resources/css/ifdd.css") == "0o644"
    assert mode(work / "keycloak/realm/values_dev.toml") == "0o644"
    assert mode(work / "keycloak/secrets/token") == "0o600"
    assert mode(work / "backend/certs/extra-root.crt") == "0o644"
    assert mode(work / "backend/certs/ca.crt") == "0o644"
    assert mode(work / "proxy/certs/ca-bundle.crt") == "0o644"


def test_kept_database_dumps_come_back_into_a_new_keycloak(tmp_path, templates):
    kept = tmp_path / "state" / "keycloak" / "backups" / "daily"
    kept.mkdir(parents=True)
    (kept / "keycloak-20261117.sql.gz").write_text("old")
    settings = settings_for(tmp_path, templates, "services: [proxy, keycloak]\n")
    _, lines = run_create(settings)
    dump = settings["workdir"] / "keycloak" / "backups" / "daily" / "keycloak-20261117.sql.gz"
    assert dump.read_text() == "old"
    assert any("Restored keycloak/backups/" in line for line in lines)
    keycloak = settings["workdir"] / "keycloak"
    assert git(keycloak, "status", "--porcelain") == ""
    assert not [n for n in git(keycloak, "ls-files").split() if n.startswith("backups/")]
