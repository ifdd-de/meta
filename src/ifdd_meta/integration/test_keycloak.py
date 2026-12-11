"""Keycloak: discovery and the client credentials of the services."""

import pytest


def test_discovery(installation, http):
    if not installation.has("keycloak"):
        pytest.skip("no keycloak instance")
    realm = installation.variables["ifdd_oidc_realm"]
    answer = http.get(f"{realm}/.well-known/openid-configuration")
    assert answer.status_code == 200, f"HTTP {answer.status_code}: {answer.text[:300]}"
    assert answer.json()["issuer"] == realm, answer.json()["issuer"]


def test_further_realms_exist(installation, http):
    """Each realm of ifdd_keycloak_extra_realms, imported from its values file (files:)."""
    if not installation.has("keycloak"):
        pytest.skip("no keycloak instance")
    names = [r.strip() for r in installation.variables["ifdd_keycloak_extra_realms"].split(",")]
    names = [name for name in names if name]
    if not names:
        pytest.skip("no further realms")
    base = installation.variables["ifdd_oidc_realm"].rsplit("/realms/", 1)[0]
    for name in names:
        realm = f"{base}/realms/{name}"
        answer = http.get(f"{realm}/.well-known/openid-configuration")
        assert answer.status_code == 200, realm
        assert answer.json()["issuer"] == realm, answer.json()["issuer"]


@pytest.mark.parametrize("client", ["ct", "api", "ingest"])
def test_client_credentials(tokens, client):
    assert tokens(client).count(".") == 2, "not a signed JWT"  # the token is never shown


def test_add_context_group(installation, admin):
    """The group of a further context pattern grants the pattern; a second call changes nothing."""
    from ifdd_meta import keycloak

    client = installation.variables["ifdd_oidc_backend_client_id"]
    pattern = "probe.example.ifdd.de"
    group = keycloak.CONTEXT_GROUP_PREFIX + pattern
    try:
        assert len(admin.add_context_group(client, pattern)) == 3
        assert admin.add_context_group(client, pattern) == []
        owner = admin.client_uuid(client)
        group_id = admin._find_group(group)
        mapped, _ = admin.call("GET", f"/groups/{group_id}/role-mappings/clients/{owner}")
        assert [r["name"] for r in mapped] == [pattern]
    finally:
        admin.delete_group(group)
        admin.delete_client_role(client, pattern)
        # the admin is shared by the session; test_client removes the roles it lists
        if (client, pattern) in admin.created_roles:
            admin.created_roles.remove((client, pattern))
