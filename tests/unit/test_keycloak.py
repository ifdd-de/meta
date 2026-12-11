"""keycloak.py against a fake Keycloak (only the admin calls ifdd-meta makes).

The fake follows the Keycloak admin REST API as ifdd-meta uses it; the real
API is exercised by the integration run (fixture test_client).
"""

import json
import re
import threading
import urllib.parse
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest

from ifdd_meta import keycloak

ADMIN_TOKEN = "admin-token"
REALM = "ifdd"


class FakeKeycloak:
    def __init__(self):
        self.clients = {
            "u-ifdd": {"clientId": "ifdd", "roles": {"ifdd_nodes_ro": {}, "ifdd_nodes_rw": {}}},
            "u-rm": {"clientId": "realm-management", "roles": {"manage-users": {}}},
        }
        self.scopes = {"s-ro": "ifdd_nodes_ro", "s-roles": "roles"}
        self.groups = {
            "g-readers": "ifdd_nodes_readers",
            "g-writers": "ifdd_nodes_writers",
            "g-wf": "ifdd_wf_admins",
        }
        self.realm_roles = {"readonly", "admin"}
        self.users: dict[str, dict] = {}
        self.admin_token = ADMIN_TOKEN
        self.logins = 0
        self.calls: list[tuple[str, str]] = []
        self.fail: str | None = None  # regex of a path that answers 500
        self.mappings: list[tuple[str, str, list[str]]] = []
        self.default_scopes: list[tuple[str, str]] = []
        self.group_roles: dict[tuple[str, str], list[str]] = {}

    def answer(self, method, path, query, body):
        self.calls.append((method, path))
        if self.fail and re.search(self.fail, path):
            return 500, {"error": "injected"}
        if path == "/realms/master/protocol/openid-connect/token":
            if body.get("username") == ["admin"] and body.get("password") == ["pw"]:
                self.logins += 1
                self.admin_token = f"{ADMIN_TOKEN}-{self.logins}"
                return 200, {"access_token": self.admin_token}
            return 401, {"error": "invalid_grant"}
        if path == f"/realms/{REALM}/protocol/openid-connect/token":
            for client in self.clients.values():
                if [client["clientId"]] == body.get("client_id"):
                    if [client.get("secret")] == body.get("client_secret"):
                        return 200, {"access_token": f"token-of-{client['clientId']}"}
            return 401, {"error": "unauthorized_client"}
        return self.admin(method, path.removeprefix(f"/admin/realms/{REALM}"), query, body)

    def admin(self, method, path, query, body):
        if path == "/clients" and method == "GET":
            wanted = query.get("clientId", [None])[0]
            return 200, [
                {"id": uuid, "clientId": c["clientId"]}
                for uuid, c in self.clients.items()
                if c["clientId"] == wanted
            ]
        if path == "/clients" and method == "POST":
            uuid = f"u-{len(self.clients)}"
            self.clients[uuid] = {**body, "roles": {}, "secret": f"secret-{uuid}"}
            return 201, None
        if path == "/client-scopes":
            return 200, [{"id": i, "name": n} for i, n in self.scopes.items()]
        match = re.fullmatch(r"/clients/([^/]+)(/.*)?", path)
        if not match or match.group(1) not in self.clients:
            return 404, {"error": "not found"}
        uuid, rest = match.group(1), match.group(2) or ""
        client = self.clients[uuid]
        if rest == "" and method == "DELETE":
            del self.clients[uuid]
            return 204, None
        if rest == "/roles" and method == "POST":
            client["roles"][body["name"]] = {}
            return 201, None
        role = re.fullmatch(r"/roles/(.+)", rest)
        if role:
            name = urllib.parse.unquote(role.group(1))
            if name not in client["roles"]:
                return 404, {"error": "role not found"}
            if method == "DELETE":
                del client["roles"][name]
                return 204, None
            return 200, {"id": f"r-{name}", "name": name}
        scope = re.fullmatch(r"/default-client-scopes/(.+)", rest)
        if scope and method == "PUT":
            self.default_scopes.append((uuid, scope.group(1)))
            return 204, None
        if rest == "/service-account-user":
            return 200, {"id": f"user-{uuid}"}
        if rest == "/client-secret":
            return 200, {"value": client["secret"]}
        mapping = re.fullmatch(r"/scope-mappings/clients/(.+)", rest)
        if mapping and method == "POST":
            self.mappings.append(("scope", mapping.group(1), [r["name"] for r in body]))
            return 204, None
        return 404, {"error": "unknown"}

    def user_calls(self, method, path, query, body):
        prefix = f"/admin/realms/{REALM}"
        if path == f"{prefix}/users" and method == "GET":
            name = query.get("username", [None])[0]
            assert query.get("exact") == ["true"]
            return 200, [{"id": i, "username": u["username"]} for i, u in self.users.items()
                         if u["username"] == name]  # fmt: skip
        if path == f"{prefix}/users" and method == "POST":
            self.users[f"user-{len(self.users)}"] = {**body, "groups": [], "realm": []}
            return 201, None
        if path == f"{prefix}/groups" and method == "POST":
            if body["name"] in self.groups.values():
                return 409, {"error": "exists"}
            self.groups[f"g-{len(self.groups)}"] = body["name"]
            return 201, None
        if path == f"{prefix}/groups":
            name = query.get("search", [None])[0]
            return 200, [{"id": i, "name": n} for i, n in self.groups.items() if name in n]
        group = re.fullmatch(rf"{prefix}/groups/([^/]+)(/.*)?", path)
        if group:
            gid, rest = group.group(1), group.group(2) or ""
            if gid not in self.groups:
                return 404, {"error": "no group"}
            if rest == "" and method == "DELETE":
                del self.groups[gid]
                return 204, None
            mapping = re.fullmatch(r"/role-mappings/clients/(.+)", rest)
            if mapping:
                key = (gid, mapping.group(1))
                if method == "GET":
                    return 200, [{"name": n} for n in self.group_roles.get(key, [])]
                self.group_roles.setdefault(key, []).extend(r["name"] for r in body)
                return 204, None
        role = re.fullmatch(rf"{prefix}/roles/(.+)", path)
        if role:
            name = urllib.parse.unquote(role.group(1))
            return (200, {"name": name}) if name in self.realm_roles else (404, {"error": "no"})
        match = re.fullmatch(rf"{prefix}/users/([^/]+)(/.*)?", path)
        if not match:
            return None
        user, rest = self.users.get(match.group(1)), match.group(2) or ""
        clients = re.fullmatch(r"/role-mappings/clients/(.+)", rest)
        if clients and method == "POST":  # users and service accounts of clients
            if self.fail and re.search(self.fail, path):
                return 500, {"error": "injected"}
            self.mappings.append(("user", clients.group(1), [r["name"] for r in body]))
            return 204, None
        if user is None:
            return 404, {"error": "no user"}
        if rest == "" and method == "DELETE":
            del self.users[match.group(1)]
            return 204, None
        group = re.fullmatch(r"/groups/(.+)", rest)
        if group and method == "PUT":  # Keycloak: joining a group twice changes nothing
            if self.groups[group.group(1)] not in user["groups"]:
                user["groups"].append(self.groups[group.group(1)])
            return 204, None
        if rest == "/reset-password" and method == "PUT":
            user["credentials"] = [body]
            return 204, None
        if rest == "/role-mappings/realm" and method == "POST":  # granted twice: kept once
            user["realm"] += [r["name"] for r in body if r["name"] not in user["realm"]]
            return 204, None
        return None


@pytest.fixture
def fake():
    state = FakeKeycloak()

    class Handler(BaseHTTPRequestHandler):
        def handle_any(self):
            url = urllib.parse.urlsplit(self.path)
            raw = self.rfile.read(int(self.headers.get("Content-Length") or 0))
            if self.headers.get("Content-Type", "").startswith("application/x-www-form"):
                body = urllib.parse.parse_qs(raw.decode())
            else:
                body = json.loads(raw) if raw else None
            if url.path.startswith("/admin/") and (
                self.headers.get("Authorization") != f"Bearer {state.admin_token}"
            ):
                status, payload = 401, {"error": "no admin token"}
            else:
                users = state.user_calls(
                    self.command, url.path, urllib.parse.parse_qs(url.query), body
                )
                status, payload = users or state.answer(
                    self.command, url.path, urllib.parse.parse_qs(url.query), body or {}
                )
            data = json.dumps(payload).encode() if payload is not None else b""
            self.send_response(status)
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)

        do_GET = do_POST = do_PUT = do_DELETE = handle_any

        def log_message(self, *args):
            pass

    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    state.url = f"http://127.0.0.1:{server.server_address[1]}"
    yield state
    server.shutdown()


def admin(fake, password="pw"):
    return keycloak.Admin(fake.url, REALM, "admin", password, keycloak.ssl_context(None))


def test_wrong_admin_password_is_reported_without_it(fake):
    with pytest.raises(keycloak.KeycloakError) as error:
        admin(fake, password="wrong-password")
    assert "login as admin (master) failed" in str(error.value)
    assert "wrong-password" not in str(error.value)


def test_add_service_client_maps_roles_scopes_and_patterns(fake):
    api = admin(fake)
    uuid = api.add_service_client(
        "probe",
        {"ifdd": ["ifdd_nodes_ro", "ops.example.ifdd.de"]},
        default_scopes=["ifdd_nodes_ro"],
        create_roles=True,
    )
    created = fake.clients[uuid]
    assert created["clientId"] == "probe"
    assert created["serviceAccountsEnabled"] is True
    assert created["fullScopeAllowed"] is False
    assert created["publicClient"] is False
    assert fake.default_scopes == [(uuid, "s-ro")]
    roles = ["ifdd_nodes_ro", "ops.example.ifdd.de"]
    assert fake.mappings == [("user", "u-ifdd", roles), ("scope", "u-ifdd", roles)]
    assert api.created_roles == [("ifdd", "ops.example.ifdd.de")]
    token = keycloak.client_token(
        keycloak.ssl_context(None), f"{fake.url}/realms/{REALM}", "probe", api.client_secret(uuid)
    )
    assert token == "token-of-probe"


def test_missing_role_is_an_error_without_create_roles(fake):
    with pytest.raises(keycloak.KeycloakError, match="HTTP 404"):
        admin(fake).add_service_client("probe", {"ifdd": ["ops.example.ifdd.de"]})
    assert [c["clientId"] for c in fake.clients.values()] == ["ifdd", "realm-management"]


def test_existing_client_and_blocked_roles_are_refused(fake):
    api = admin(fake)
    with pytest.raises(keycloak.KeycloakError, match="exists already"):
        api.add_service_client("ifdd", {})
    with pytest.raises(keycloak.KeycloakError, match="realm-management are blocked"):
        api.add_service_client("probe", {"realm-management": ["manage-users"]})


def test_unknown_scope_is_refused_before_the_client_exists(fake):
    with pytest.raises(keycloak.KeycloakError, match="client scopes not found: nope"):
        admin(fake).add_service_client("probe", {}, default_scopes=["nope"])
    assert ("POST", f"/admin/realms/{REALM}/clients") not in fake.calls


def test_a_failed_mapping_removes_the_new_client(fake):
    fake.fail = r"/scope-mappings/"
    with pytest.raises(keycloak.KeycloakError, match="HTTP 500"):
        admin(fake).add_service_client("probe", {"ifdd": ["ifdd_nodes_ro"]})
    assert "probe" not in [c["clientId"] for c in fake.clients.values()]


def test_created_roles_can_be_removed_again(fake):
    api = admin(fake)
    uuid = api.add_service_client("probe", {"ifdd": ["new.pattern"]}, create_roles=True)
    api.delete_client(uuid)
    for owner, role in api.created_roles:
        api.delete_client_role(owner, role)
    assert set(fake.clients["u-ifdd"]["roles"]) == {"ifdd_nodes_ro", "ifdd_nodes_rw"}
    assert uuid not in fake.clients


def test_add_user_with_password_groups_and_roles(fake):
    api = admin(fake)
    uuid = api.add_user(
        "reader",
        "pw-of-reader",
        groups=["ifdd_nodes_readers"],
        realm_roles=["readonly"],
        roles={"ifdd": ["ifdd_nodes_ro"]},
    )
    user = fake.users[uuid]
    assert (user["username"], user["enabled"], user["emailVerified"]) == ("reader", True, True)
    assert user["email"] and user["firstName"] and user["lastName"]  # no profile form at login
    password = {"type": "password", "value": "pw-of-reader", "temporary": False}
    assert user["credentials"] == [password]
    assert (user["groups"], user["realm"]) == (["ifdd_nodes_readers"], ["readonly"])
    assert fake.mappings == [("user", "u-ifdd", ["ifdd_nodes_ro"])]
    api.delete_user(uuid)
    assert fake.users == {}


def test_add_user_checks_before_it_creates(fake):
    api = admin(fake)
    for kwargs, message in [
        ({"groups": ["ifdd_nodes"]}, "group ifdd_nodes not found"),  # only an exact name
        ({"realm_roles": ["superuser"]}, "HTTP 404"),
        ({"roles": {"realm-management": ["manage-users"]}}, "are blocked"),
    ]:
        with pytest.raises(keycloak.KeycloakError, match=message):
            api.add_user("probe", "pw", **kwargs)
    assert fake.users == {}
    api.add_user("probe", "pw")
    with pytest.raises(keycloak.KeycloakError, match="exists already"):
        api.add_user("probe", "pw")


def test_a_failed_role_mapping_removes_the_new_user(fake):
    fake.fail = r"/users/.*/role-mappings/clients/"
    with pytest.raises(keycloak.KeycloakError, match="HTTP 500"):
        admin(fake).add_user("probe", "pw", roles={"ifdd": ["ifdd_nodes_ro"]})
    assert fake.users == {}


def test_an_expired_admin_token_is_renewed_once(fake):
    api = admin(fake)
    fake.admin_token = "expired"  # the token api holds is no longer accepted
    assert api.client_uuid("ifdd") == "u-ifdd"
    assert fake.logins == 2
    fake.admin_token = "expired"
    fake.fail = r"^/admin/"  # still refused after the new login: the error surfaces
    with pytest.raises(keycloak.KeycloakError, match="HTTP 500"):
        api.client_uuid("ifdd")


def test_ensure_user_creates_and_then_updates(fake):
    api = admin(fake)
    uuid, created = api.ensure_user(
        "ifdd-demo", "first", groups=["ifdd_nodes_readers"], first_name="IFDD", last_name="Demo"
    )
    assert created
    user = fake.users[uuid]
    assert (user["firstName"], user["lastName"]) == ("IFDD", "Demo")
    user["groups"].append("ifdd_wf_admins")  # added by an operator
    assert user["realm"] == []
    again, created = api.ensure_user(
        "ifdd-demo",
        "second",
        groups=["ifdd_nodes_readers", "ifdd_nodes_writers"],
        realm_roles=["readonly"],
    )
    assert (again, created) == (uuid, False)
    assert user["realm"] == ["readonly"]
    api.ensure_user("ifdd-demo", "second", realm_roles=["readonly"])
    assert user["realm"] == ["readonly"]
    assert user["credentials"] == [{"type": "password", "value": "second", "temporary": False}]
    assert user["groups"] == ["ifdd_nodes_readers", "ifdd_wf_admins", "ifdd_nodes_writers"]
    assert len(fake.users) == 1


def test_ensure_user_checks_the_groups_before_it_changes_anything(fake):
    api = admin(fake)
    uuid, _ = api.ensure_user("ifdd-demo", "first")
    with pytest.raises(keycloak.KeycloakError, match="group nope not found"):
        api.ensure_user("ifdd-demo", "second", groups=["nope"])
    with pytest.raises(keycloak.KeycloakError, match="HTTP 404"):
        api.ensure_user("ifdd-demo", "second", realm_roles=["superuser"])
    assert fake.users[uuid]["credentials"][0]["value"] == "first"


def test_ensure_user_grants_realm_roles_to_a_new_user(fake):
    uuid, created = admin(fake).ensure_user("ifdd-demo", "pw", realm_roles=["readonly"])
    assert created and fake.users[uuid]["realm"] == ["readonly"]


def test_add_context_group_creates_role_group_and_mapping_once(fake):
    a = admin(fake)
    assert a.add_context_group("ifdd", "grid.example.ifdd.de") == [
        "role grid.example.ifdd.de of ifdd",
        "group ifdd_ctx_grid.example.ifdd.de",
        "role grid.example.ifdd.de in group ifdd_ctx_grid.example.ifdd.de",
    ]
    group = next(i for i, n in fake.groups.items() if n == "ifdd_ctx_grid.example.ifdd.de")
    assert fake.group_roles == {(group, "u-ifdd"): ["grid.example.ifdd.de"]}
    # a second call changes nothing
    assert admin(fake).add_context_group("ifdd", "grid.example.ifdd.de") == []
    assert fake.group_roles == {(group, "u-ifdd"): ["grid.example.ifdd.de"]}


def test_add_context_group_completes_an_existing_group(fake):
    fake.groups["g-ctx"] = "ifdd_ctx_ops.example.ifdd.de"
    fake.clients["u-ifdd"]["roles"]["ops.example.ifdd.de"] = {}
    assert admin(fake).add_context_group("ifdd", "ops.example.ifdd.de") == [
        "role ops.example.ifdd.de in group ifdd_ctx_ops.example.ifdd.de"
    ]
    assert ("POST", f"/admin/realms/{REALM}/groups") not in fake.calls


def test_add_context_group_needs_the_client(fake):
    with pytest.raises(keycloak.KeycloakError, match="client other not found"):
        admin(fake).add_context_group("other", "grid.example.ifdd.de")
    assert "ifdd_ctx_grid.example.ifdd.de" not in fake.groups.values()


@pytest.mark.parametrize("pattern", ["grid.example.ifdd.de", "ifdd.de", "a-b.c1.de"])
def test_context_pattern_accepts(pattern):
    assert keycloak.CONTEXT_PATTERN.fullmatch(pattern)


@pytest.mark.parametrize(
    "pattern", ["ifdd", "IFDD.de", "ifdd_x.de", "-a.de", "a..de", "a.de.", "a b.de"]
)
def test_context_pattern_rejects(pattern):
    assert not keycloak.CONTEXT_PATTERN.fullmatch(pattern)
