"""The entries of ``data/services.yaml`` fit together."""

import pytest

from ifdd_meta import catalogue
from ifdd_meta.catalogue import CATALOGUE, SERVICES, Service, having


@pytest.mark.parametrize("key", ["needs", "needs_local"])
def test_a_service_needs_only_known_services(key):
    for name, service in CATALOGUE.items():
        assert set(getattr(service, key)) <= set(SERVICES) - {name}, name


def test_what_is_needed_on_the_same_server_is_needed():
    for name, service in CATALOGUE.items():
        assert set(service.needs_local) <= set(service.needs), name


def test_no_two_services_share_a_host_label():
    labels = [CATALOGUE[name].host for name in having("host")]
    labels += [catalogue.DASHBOARD_LABEL, catalogue.GIT_LABEL]
    assert len(labels) == len(set(labels))


def test_the_env_file_of_every_instance_is_protected():
    for name, service in CATALOGUE.items():
        assert ".env" in service.skip, name


def test_client_secrets_have_a_known_kind_and_a_protected_target():
    for name in having("client_secret"):
        secret = CATALOGUE[name].client_secret
        assert secret.kind in ("file", "new-file", "env", "kestra"), name
        assert bool(secret.name) == (secret.kind in ("env", "kestra")), name
        assert secret.path.split("/")[0] in CATALOGUE[name].skip, name


def test_an_unknown_key_is_an_error():
    with pytest.raises(TypeError):
        Service(skip=(), hots="ts")
    with pytest.raises(KeyError):
        having("hots")
