"""The UI of one backend may ask another backend for names.

Code under test: ``_other_backends()`` and ``derive()`` in ``ifdd_meta/compiler.py``.

Before
    ``ifdd_ui_other_backends`` was unknown to compile, and the content security policy
    (CSP) of the UI allowed its own services only. The browser refused every request
    to another backend.

After
    For each entry with a ``realm`` the CSP allows what the UI needs over there: the
    hidden sign-in and the request for names. An entry without ``realm`` is only a
    link and opens nothing.
"""

import json

import pytest
from descriptions import services

from ifdd_meta import compiler
from ifdd_meta.description import load

NORTH = "north.grid.example.ifdd.de"
LINK = {"url": f"https://rest.{NORTH}:3443", "ui": f"https://ui.{NORTH}", "title": "Grid North"}
REALM = f"https://id.{NORTH}/realms/ifdd"


@pytest.fixture
def policy(tmp_path):
    """The CSP of the UI as directive -> sources, for these other backends."""

    def compiled(*backends: dict) -> dict[str, list[str]]:
        path = tmp_path / "installation.yaml"
        path.write_text(
            "installation: south\nhosts: {suffix: south.grid.example.ifdd.de}\n"
            + services(ui=f"settings: {{other_backends: '{json.dumps(backends)}'}}")
        )
        csp = compiler.compile_description(load(path)).values["ifdd_proxy_csp_ui"]
        parts = [part.split() for part in csp.split(";")]
        return {directive: sources for directive, *sources in parts}

    return compiled


# --- new: a backend that is asked for names ---------------------------------------------


def test_the_hidden_sign_in_over_there_is_allowed(policy):
    csp = policy({**LINK, "realm": REALM})
    assert f"https://id.{NORTH}" in csp["frame-src"]
    assert f"https://id.{NORTH}" in csp["connect-src"]


def test_the_hidden_sign_in_may_end_in_a_page_of_the_ui_itself(policy):
    csp = policy({**LINK, "realm": REALM})
    assert "'self'" in csp["frame-src"]
    assert csp["frame-ancestors"] == ["'self'"]


def test_the_request_for_names_is_allowed_with_its_port(policy):
    csp = policy({**LINK, "realm": REALM})
    assert f"https://rest.{NORTH}:3443" in csp["connect-src"]
    assert f"https://rest.{NORTH}:3443" not in csp["frame-src"]


def test_two_backends_of_one_realm_are_listed_once(policy):
    csp = policy({**LINK, "realm": REALM}, {**LINK, "realm": REALM})
    assert csp["connect-src"].count(f"https://id.{NORTH}") == 1


def test_an_entry_that_lacks_its_address_is_refused(policy):
    with pytest.raises(compiler.CompileError, match="ifdd_ui_other_backends"):
        policy({"realm": REALM})


# --- new: a backend that is only a link -------------------------------------------------


def test_a_link_opens_nothing(policy):
    assert policy(LINK) == policy()


def test_without_other_backends_nobody_may_frame_the_ui(policy):
    assert policy()["frame-ancestors"] == ["'none'"]
