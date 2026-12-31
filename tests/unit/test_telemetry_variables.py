"""The backend's reports to an OpenTelemetry collector can be set per installation.

Code under test: ``ifdd_be_enable_otel`` and ``ifdd_be_otlp_endpoint`` in
``ifdd_meta/data/defaults.yaml``.

Before
    The variables file did not know the switch and the address of the collector.
    ``config check`` reported them as missing with the template that has them.

After
    Both are variables. No installation reports anything unless it says so.
"""

import pytest

from ifdd_meta import compiler
from ifdd_meta.description import load

COLLECTOR = "http://otel-collector:4318"


@pytest.fixture
def compiled(tmp_path):
    def values(text: str = "") -> dict:
        path = tmp_path / "installation.yaml"
        path.write_text(f"installation: south\n{text}")
        return compiler.compile_description(load(path)).values

    return values


def test_reporting_is_off_by_default(compiled):
    values = compiled()
    assert values.get("ifdd_be_enable_otel") == "n"
    assert values.get("ifdd_be_otlp_endpoint") == ""


def test_an_installation_may_switch_it_on(compiled):
    values = compiled(
        f"overrides:\n  ifdd_be_enable_otel: 'y'\n  ifdd_be_otlp_endpoint: {COLLECTOR}\n"
    )
    assert values["ifdd_be_enable_otel"] == "y"
    assert values["ifdd_be_otlp_endpoint"] == COLLECTOR


def test_it_is_a_choice_of_the_backend_alone(compiled):
    """Switching it on changes nothing else in the installation."""
    before = compiled()
    after = compiled(
        f"overrides: {{ifdd_be_enable_otel: 'y', ifdd_be_otlp_endpoint: '{COLLECTOR}'}}\n"
    )
    changed = {name for name in after if after[name] != before.get(name)}
    assert changed == {"ifdd_be_enable_otel", "ifdd_be_otlp_endpoint"}
