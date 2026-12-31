"""One name for a role, in the backend and in the realm.

Code under test: ``ifdd_be_role_nodes_erase`` and ``ifdd_be_role_names_read`` in
``ifdd_meta/data/defaults.yaml``.

Before
    The variables file did not know the roles for erasing documents and for reading
    names. ``config check`` reported them as missing with the templates that have them,
    and other names could only be set per template.

After
    Both are shared variables like the other roles: one value for be and keycloak.
"""

import pytest
from descriptions import services

from ifdd_meta import compiler
from ifdd_meta.description import load

DEFAULTS = {
    "ifdd_be_role_nodes_erase": "ifdd_nodes_erase",
    "ifdd_be_role_names_read": "ifdd_names_ro",
}


@pytest.fixture
def compiled(tmp_path):
    def values(be: str = "") -> dict:
        path = tmp_path / "installation.yaml"
        path.write_text("installation: south\n" + services(be=be))
        return compiler.compile_description(load(path)).values

    return values


@pytest.mark.parametrize("variable", DEFAULTS)
def test_the_defaults_are_those_of_the_templates(compiled, variable):
    assert compiled().get(variable) == DEFAULTS[variable]


@pytest.mark.parametrize("variable", DEFAULTS)
def test_an_installation_may_choose_another_name(compiled, variable):
    values = compiled(f"settings: {{{variable.removeprefix('ifdd_be_')}: example_role}}")
    assert values[variable] == "example_role"


def test_every_role_has_a_name_of_its_own(compiled):
    roles = [value for name, value in compiled().items() if name.startswith("ifdd_be_role_")]
    assert len(roles) == 5
    assert len(set(roles)) == 5
