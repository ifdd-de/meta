"""Several installations on one Docker host.

Code under test: ``_prefixed()`` in ``ifdd_meta/compiler.py``; ``load()`` in
``ifdd_meta/description.py``.

Before
    Every installation had the same project names (``be``, ``ui``, …) and the same
    network. The second one on a host replaced the containers of the first one.

After
    ``prefix`` in the description stands before every project slug and network, and
    the proxy sees only the containers of its own compose projects.
"""

import re

import pytest
from descriptions import services

from ifdd_meta import compiler
from ifdd_meta.description import DescriptionError, load


@pytest.fixture
def compiled(tmp_path):
    def values(line: str = "") -> dict:
        path = tmp_path / "installation.yaml"
        path.write_text(f"installation: south\n{line}{services()}")
        return compiler.compile_description(load(path)).values

    return values


def names(values: dict) -> dict:
    """Everything that is a name on the Docker host."""
    return {k: v for k, v in values.items() if k.endswith(("_prj_slug", "_network"))}


# --- new --------------------------------------------------------------------------------


def test_two_installations_share_no_name(compiled):
    south, north = (names(compiled(f"prefix: {p}\n")) for p in ("south", "north"))
    assert south.keys() == north.keys()
    assert not set(south.values()) & set(north.values())


def test_the_names_start_with_the_prefix(compiled):
    values = compiled("prefix: south\n")
    assert all(name.startswith("south-") for name in names(values).values())
    assert values["ifdd_proxy_network"] == "south-proxy-net"


def test_the_proxy_sees_the_projects_with_the_prefix_only(compiled):
    constraint = compiled("prefix: south\n")["ifdd_proxy_docker_constraints"]
    label, pattern = re.fullmatch(r"LabelRegex\(`(.+)`, `(.+)`\)", constraint).groups()

    assert label == "com.docker.compose.project"
    assert re.match(pattern, "south-backend")
    assert not re.match(pattern, "north-backend")
    assert not re.match(pattern, "southern-backend")


def test_the_titles_people_read_stay(compiled):
    assert compiled("prefix: south\n")["ifdd_be_prj_name"] == "Backend"


@pytest.mark.parametrize("prefix", ["South", "south_1", "-south", "7.5"])
def test_what_docker_would_not_take_is_refused(compiled, prefix):
    with pytest.raises(DescriptionError, match="prefix"):
        compiled(f"prefix: {prefix}\n")


# --- unchanged --------------------------------------------------------------------------


def test_without_a_prefix_the_names_are_the_defaults(compiled):
    values = compiled()
    assert values["ifdd_proxy_network"] == "proxy-net"
    assert values.get("ifdd_proxy_docker_constraints", "") == ""
