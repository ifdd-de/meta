import os

import pytest
from descriptions import services
from typer.testing import CliRunner

from ifdd_meta.cli import app

runner = CliRunner()


def test_help_lists_the_config_command():
    result = runner.invoke(app, ["--help"])
    assert result.exit_code == 0
    assert "config" in result.output


def test_config_show_prints_values_and_sources(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    monkeypatch.delenv("IFDD_META_SETTINGS", raising=False)
    (tmp_path / "ifdd-meta.yaml").write_text("templates:\n  ref: v26.11.1\n")
    result = runner.invoke(app, ["--workdir", "w", "config", "show"])
    assert result.exit_code == 0, result.output
    lines = result.output.splitlines()
    assert lines[0] == f"settings file: {tmp_path / 'ifdd-meta.yaml'}"
    assert any(
        line.startswith("templates.ref") and "v26.11.1" in line and "[ifdd-meta.yaml]" in line
        for line in lines
    )
    assert any(line.startswith("workdir") and "[command line]" in line for line in lines)


def test_invalid_settings_exit_with_1(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    monkeypatch.delenv("IFDD_META_SETTINGS", raising=False)
    result = runner.invoke(app, ["--environment", "staging", "config", "show"])
    assert result.exit_code == 1
    assert "error: environment (command line)" in result.output


def test_compile_writes_and_check_compares(tmp_path):
    description = tmp_path / "installation.yaml"
    description.write_text("installation: x\n" + services())
    result = runner.invoke(app, ["compile", str(description)])
    assert result.exit_code == 0, result.output
    assert (tmp_path / "cookiecutter_all.yaml").is_file()
    assert runner.invoke(app, ["compile", "--check", str(description)]).exit_code == 0
    (tmp_path / "hosts.txt").write_text("edited by hand\n")
    result = runner.invoke(app, ["compile", "--check", str(description)])
    assert result.exit_code == 1
    assert "hosts.txt is missing or out of date" in result.output


def test_compile_reports_an_invalid_description(tmp_path):
    description = tmp_path / "installation.yaml"
    description.write_text("installation: x\ntls: acme\n")
    result = runner.invoke(app, ["compile", str(description)])
    assert result.exit_code == 1
    assert "error:" in result.output


def test_unknown_option_is_a_usage_error():
    result = runner.invoke(app, ["--nope", "config", "show"])
    assert result.exit_code == 2


def test_test_command_needs_a_settings_file(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    monkeypatch.delenv("IFDD_META_SETTINGS", raising=False)
    result = runner.invoke(app, ["test"])
    assert result.exit_code == 1
    assert "need a settings file" in result.output


class FakeAdmin:
    def __init__(self):
        self.realms = []  # the realm of each from_settings
        self.added = []
        self.deleted = []
        self.created_roles = [("ifdd", "ops.example.ifdd.de")]

    def add_service_client(self, client_id, roles, default_scopes, create_roles):
        self.added.append((client_id, roles, default_scopes, create_roles))
        return "uuid-1"

    def client_secret(self, uuid):
        return "generated-secret"

    def add_user(self, username, password, **kwargs):
        if username == "taken":
            from ifdd_meta.keycloak import KeycloakError

            raise KeycloakError("user taken exists already")
        self.added.append((username, password, kwargs))
        return "user-1"

    def delete_client(self, uuid):
        self.deleted.append(uuid)

    def add_context_group(self, client_id, pattern):
        self.added.append((client_id, pattern))
        if pattern == "known.example.ifdd.de":
            return []
        return [f"group ctx_{pattern}"]


def add_client(tmp_path, monkeypatch, *args, command="add-client"):
    from ifdd_meta import keycloak

    monkeypatch.chdir(tmp_path)
    monkeypatch.delenv("IFDD_META_SETTINGS", raising=False)
    fake = FakeAdmin()

    def from_settings(cls, settings, realm=None):
        fake.realms.append(realm)
        return fake

    monkeypatch.setattr(keycloak.Admin, "from_settings", classmethod(from_settings))
    return fake, runner.invoke(app, ["keycloak", command, *args])


def test_add_client_writes_the_secret_only_into_the_file(tmp_path, monkeypatch):
    fake, result = add_client(
        tmp_path, monkeypatch, "probe", "--secret-file", "probe.secret",
        "--role", "ifdd:ifdd_nodes_ro", "--role", "ifdd:ops.example.ifdd.de",
        "--role", "ifdd-ts-api:ifdd_ts_ro", "--default-scope", "ifdd_nodes_ro", "--create-roles",
    )  # fmt: skip
    assert result.exit_code == 0, result.output
    assert fake.added == [
        (
            "probe",
            {"ifdd": ["ifdd_nodes_ro", "ops.example.ifdd.de"], "ifdd-ts-api": ["ifdd_ts_ro"]},
            ["ifdd_nodes_ro"],
            True,
        )
    ]
    secret = tmp_path / "probe.secret"
    assert secret.read_text() == "generated-secret"
    assert secret.stat().st_mode & 0o777 == 0o600
    assert "generated-secret" not in result.output
    assert "created role ops.example.ifdd.de of ifdd" in result.output


def test_add_client_refuses_an_existing_secret_file_and_bad_roles(tmp_path, monkeypatch):
    (tmp_path / "probe.secret").write_text("old")
    fake, result = add_client(tmp_path, monkeypatch, "probe", "--secret-file", "probe.secret")
    assert result.exit_code == 1
    assert "exists already" in result.output
    assert fake.added == []
    fake, result = add_client(
        tmp_path, monkeypatch, "probe", "--secret-file", "new.secret", "--role", "ifdd_nodes_ro"
    )
    assert result.exit_code == 2
    assert fake.added == []


def test_add_client_removes_the_client_if_the_secret_cannot_be_written(tmp_path, monkeypatch):
    fake, result = add_client(tmp_path, monkeypatch, "probe", "--secret-file", "no/dir/x.secret")
    assert result.exit_code == 1
    assert "target directory missing" in result.output
    assert fake.deleted == ["uuid-1"]


def test_add_user_writes_a_generated_password_only_into_the_file(tmp_path, monkeypatch):
    fake, result = add_client(
        tmp_path, monkeypatch, "reader", "--password-file", "reader.password",
        "--group", "ifdd_nodes_readers", "--realm-role", "readonly",
        "--role", "ifdd:ops.example.ifdd.de", "--create-roles", "--temporary",
        command="add-user",
    )  # fmt: skip
    assert result.exit_code == 0, result.output
    [(username, password, options)] = fake.added
    assert username == "reader" and len(password) >= 20
    assert options == {
        "groups": ["ifdd_nodes_readers"],
        "realm_roles": ["readonly"],
        "roles": {"ifdd": ["ops.example.ifdd.de"]},
        "create_roles": True,
        "temporary": True,
    }
    stored = tmp_path / "reader.password"
    assert stored.read_text() == password
    assert stored.stat().st_mode & 0o777 == 0o600
    assert password not in result.output


def test_add_user_removes_the_password_file_if_keycloak_refuses(tmp_path, monkeypatch):
    fake, result = add_client(
        tmp_path, monkeypatch, "taken", "--password-file", "taken.password", command="add-user"
    )
    assert result.exit_code == 1
    assert "exists already" in result.output
    assert not (tmp_path / "taken.password").exists()


def test_add_context_group_uses_the_backend_client_and_realm(tmp_path, monkeypatch):
    from ifdd_meta import keycloak

    monkeypatch.setattr(keycloak, "backend_client", lambda settings: "ifdd")
    fake, result = add_client(
        tmp_path, monkeypatch, "grid.example.ifdd.de", "--realm", "dev",
        command="add-context-group",
    )  # fmt: skip
    assert result.exit_code == 0, result.output
    assert fake.added == [("ifdd", "grid.example.ifdd.de")] and fake.realms == ["dev"]
    assert "created group ctx_grid.example.ifdd.de in realm dev" in result.output
    fake, result = add_client(
        tmp_path, monkeypatch, "known.example.ifdd.de", "--client", "other",
        command="add-context-group",
    )  # fmt: skip
    assert result.exit_code == 0 and fake.added == [("other", "known.example.ifdd.de")]
    assert "nothing to do" in result.output


@pytest.mark.parametrize("pattern", ["ifdd", "Grid.example.ifdd.de", "a_b.de"])
def test_add_context_group_refuses_what_is_no_pattern(tmp_path, monkeypatch, pattern):
    fake, result = add_client(tmp_path, monkeypatch, pattern, command="add-context-group")
    assert result.exit_code == 1 and "no context pattern" in result.output
    assert fake.added == [] and fake.realms == []


def test_local_setup_prints_commands_and_reports_errors(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    monkeypatch.delenv("IFDD_META_SETTINGS", raising=False)
    description = tmp_path / "installation.yaml"
    description.write_text("installation: nb\nhosts:\n  suffix: demo.test\n" + services())
    assert runner.invoke(app, ["compile", str(description)]).exit_code == 0
    result = runner.invoke(app, ["local-setup"])
    assert result.exit_code == 0, result.output
    assert f"< {tmp_path / 'hosts.txt'} > /dev/null" in result.output
    assert "No proxy instance yet" in result.output
    (tmp_path / "hosts.txt").unlink()
    result = runner.invoke(app, ["local-setup", "--remove"])
    assert result.exit_code == 1 and "hosts.txt missing" in result.output


def test_demo_load_needs_instances(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    monkeypatch.delenv("IFDD_META_SETTINGS", raising=False)
    (tmp_path / "ifdd-meta.yaml").write_text("variables: vars.yaml\n")
    result = runner.invoke(app, ["demo", "load"])
    assert result.exit_code == 1
    assert "no keycloak instance" in result.output


def test_update_needs_instances(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    monkeypatch.delenv("IFDD_META_SETTINGS", raising=False)
    (tmp_path / "vars.yaml").write_text("default_context: {}\n")
    (tmp_path / "ifdd-meta.yaml").write_text("variables: vars.yaml\n")
    for argv in (["update"], ["update", "--check"]):
        result = runner.invoke(app, argv)
        assert result.exit_code == 1
        assert "no instances" in result.output


def variables_file(tmp_path):
    """The variables of an installation with a further realm, as compile writes them."""
    (tmp_path / "vars.yaml").write_text(
        "default_context:\n  ifdd_keycloak_realm: ifdd-prod\n"
        "  ifdd_keycloak_extra_realms: ifdd-dev, ifdd-int\n"
        "  ifdd_ts_role_admin: admin\n  ifdd_ts_role_editor: readwrite\n"
        "  ifdd_ts_role_viewer: readonly\n"
    )
    (tmp_path / "ifdd-meta.yaml").write_text("variables: vars.yaml\n")


@pytest.mark.parametrize(("grafana", "role"), [("admin", "admin"), ("editor", "readwrite"),
                                               ("viewer", "readonly")])  # fmt: skip
def test_add_user_in_a_further_realm_with_a_grafana_role(tmp_path, monkeypatch, grafana, role):
    variables_file(tmp_path)
    fake, result = add_client(
        tmp_path, monkeypatch, "editor1", "--password-file", "e.password",
        "--realm", "ifdd-dev", "--grafana-role", grafana, "--realm-role", "extra",
        command="add-user",
    )  # fmt: skip
    assert result.exit_code == 0, result.output
    assert fake.realms == ["ifdd-dev"]
    [(_, _, options)] = fake.added
    assert options["realm_roles"] == ["extra", role]
    assert "created user editor1 in realm ifdd-dev" in result.output


def test_add_user_without_realm_and_grafana_role_keeps_the_defaults(tmp_path, monkeypatch):
    fake, result = add_client(
        tmp_path, monkeypatch, "u", "--password-file", "u.password", command="add-user"
    )
    assert result.exit_code == 0, result.output
    assert fake.realms == [None]
    assert fake.added[0][2]["realm_roles"] == []


def test_add_user_refuses_an_unknown_grafana_role_before_anything(tmp_path, monkeypatch):
    variables_file(tmp_path)
    fake, result = add_client(
        tmp_path, monkeypatch, "u", "--password-file", "u.password", "--grafana-role", "owner",
        command="add-user",
    )  # fmt: skip
    assert result.exit_code == 1
    assert "Grafana role must be one of admin, editor, viewer" in result.output
    assert fake.realms == [] and fake.added == []
    assert not (tmp_path / "u.password").exists()


def test_every_command_runs_with_umask_022(tmp_path, monkeypatch):
    """The stages run with umask 0007; ifdd-meta itself uses 0022 (cli callback)."""
    monkeypatch.chdir(tmp_path)
    monkeypatch.delenv("IFDD_META_SETTINGS", raising=False)
    before = os.umask(0o007)
    try:
        assert runner.invoke(app, ["config", "show"]).exit_code == 0
        assert os.umask(0o007) == 0o022
    finally:
        os.umask(before)
