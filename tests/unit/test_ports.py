"""An installation on other ports than 443 and 80.

Code under test: ``_port()`` and ``_check_port()`` in ``ifdd_meta/description.py``;
``derive()`` in ``ifdd_meta/compiler.py``; ``base_url()`` in
``ifdd_meta/integration/conftest.py``.

Before
    ``hosts`` took only ``suffix``. Two installations could not share one address,
    since every derived URL meant port 443.

After
    ``hosts.port`` is the HTTPS port and stands in every URL that compile derives,
    but in no host name. ``hosts.http_port`` is the port that redirects to it. Without
    them every value is the same as before.
"""

import pytest
from descriptions import services

from ifdd_meta import compiler
from ifdd_meta.description import DescriptionError, load
from ifdd_meta.integration.conftest import Installation

SUFFIX = "south.grid.example.ifdd.de"
SERVICES = services("proxy", "keycloak", "be", "ui", "schema", "type", "unit", "ct", "model")


@pytest.fixture
def compiled(tmp_path):
    """Values for a description with these ``hosts``; the suffix is always there."""

    def values(hosts: str = "", rest: str = SERVICES) -> dict:
        path = tmp_path / "installation.yaml"
        path.write_text(f"installation: south\nhosts: {{suffix: {SUFFIX}{hosts}}}\n{rest}")
        return compiler.compile_description(load(path)).values

    return values


# --- new: the port in the values --------------------------------------------------------


@pytest.mark.parametrize(
    ("variable", "url"),
    [
        ("ifdd_be_url", f"https://rest.{SUFFIX}:2443"),
        ("ifdd_ui_url", f"https://ui.{SUFFIX}:2443"),
        ("ifdd_schema_url", f"https://schema.{SUFFIX}:2443/v1"),
        ("ifdd_oidc_realm", f"https://id.{SUFFIX}:2443/realms/ifdd"),
    ],
)
def test_the_port_stands_in_the_urls(compiled, variable, url):
    assert compiled(", port: 2443")[variable] == url


def test_no_url_is_forgotten(compiled):
    """Every URL of this installation in every value, also inside policies and lists."""
    for name, value in compiled(", port: 2443").items():
        if name.startswith(("ifdd_ts_", "ifdd_wf_", "ifdd_lab_")):
            continue  # not installed here, see below
        for word in str(value).replace(";", " ").split():
            if word.startswith("https://") and SUFFIX in word:
                assert f"{SUFFIX}:2443" in word, name


def test_host_names_stay_without_the_port(compiled):
    values = compiled(", port: 2443")
    assert values["ifdd_be_host"] == f"rest.{SUFFIX}"
    assert ":2443" not in values["ifdd_proxy_internal_hosts"]


def test_the_proxy_listens_on_both_ports(compiled):
    values = compiled(", port: 2443, http_port: 2080")
    names = ("ifdd_proxy_port", "ifdd_proxy_tls_port", "ifdd_proxy_public_port")
    assert [values[name] for name in names] == ["2080", "2443", "2443"]


# --- new: what cannot work is refused ---------------------------------------------------


@pytest.mark.parametrize(
    ("hosts", "rest", "message"),
    [
        (", port: http", SERVICES, "hosts.port must be a port"),
        (", port: 70000", SERVICES, "hosts.port must be a port"),
        (", port: 80", SERVICES, "must differ"),
        (", port: 2443", "tls: letsencrypt\n" + services("proxy"), "needs port 443"),
        (
            ", port: 2443",
            services("proxy", "keycloak", "be", "schema", "ts"),
            "ts build their URLs without a port",
        ),
    ],
    ids=["no number", "too large", "same as HTTP", "Let's Encrypt", "ts knows no port"],
)
def test_a_port_that_cannot_work_is_refused(compiled, hosts, rest, message):
    with pytest.raises(DescriptionError, match=message):
        compiled(hosts, rest)


# --- new: the integration tests follow --------------------------------------------------


@pytest.mark.parametrize(
    ("port", "expected"),
    [("443", f"https://model.{SUFFIX}"), ("2443", f"https://model.{SUFFIX}:2443")],
)
def test_the_integration_tests_ask_on_the_port_of_the_installation(port, expected):
    installation = Installation.__new__(Installation)
    variables = {"ifdd_proxy_public_port": port, "ifdd_model_host": f"model.{SUFFIX}"}
    object.__setattr__(installation, "variables", variables)
    assert installation.base_url("ifdd_model_host") == expected


# --- unchanged --------------------------------------------------------------------------


def test_without_a_port_no_url_has_one(compiled):
    values = compiled()
    assert values["ifdd_be_url"] == f"https://rest.{SUFFIX}"
    assert values["ifdd_keycloak_host"] == f"id.{SUFFIX}"
    assert (values["ifdd_proxy_port"], values["ifdd_proxy_tls_port"]) == ("80", "443")
