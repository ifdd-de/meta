"""The form of the description since 26.12.14: what stands in the service blocks."""

import pytest
from descriptions import services

from ifdd_meta import compiler
from ifdd_meta.catalogue import SERVICES, owner
from ifdd_meta.description import DescriptionError, load

CORE = ("proxy", "keycloak", "schema")


@pytest.fixture
def read(tmp_path):
    def read(text: str):
        path = tmp_path / "installation.yaml"
        path.write_text(f"installation: x\n{text}")
        return load(path)

    return read


def error(call, *args) -> str:
    with pytest.raises((DescriptionError, compiler.CompileError)) as caught:
        call(*args)
    return str(caught.value)


def test_the_form_before_26_12_14_names_every_place_at_once(read):
    message = error(
        read,
        "wf_git: external\n"
        "services: [proxy, keycloak, be, schema, ts, wf]\n"
        "templates: {ref: v1, refs: {be: main}}\n"
        "overrides:\n"
        "  ifdd_wf_git_branch: main\n"
        "  ifdd_wf_docker_mode: [dind, socket]\n"
        "  ifdd_be_host: data.example.org\n"
        "  ifdd_ts_ingest_network: n\n"
        "  ifdd_ts_api_max_rows: 5\n"
        "  ifdd_nginx_image: nginx:1\n",
    )
    assert message.splitlines()[1:] == [
        "  services: write a block per service, one per line: "
        "proxy: {}, keycloak: {}, be: {}, schema: {}, ts: {}, wf: {}",
        "  wf_git: write services.wf.git: external",
        "  templates.refs.be: write services.be.ref: main",
        "  overrides.ifdd_wf_git_branch: write services.wf.settings.git_branch",
        "  overrides.ifdd_wf_docker_mode: write services.wf.settings.docker_mode: dind "
        "(only the selected entry)",
        "  overrides.ifdd_be_host: write services.be.host",
        "  overrides.ifdd_ts_ingest_network: write services.ts.settings.ingest_network",
    ]


def test_what_the_message_says_is_accepted(read):
    description = read(
        services(
            *CORE,
            be="host: data.example.org, ref: main",
            ts="settings: {ingest_network: n}",
            wf="git: external, settings: {git_branch: main, docker_mode: dind}",
        )
        + "templates: {ref: v1}\nhosts: {suffix: demo.test}\n"
        "overrides: {ifdd_ts_api_max_rows: 5, ifdd_nginx_image: nginx:1}\n"
    )
    assert description.wf_git == "external"
    assert description.refs == {"be": "main"}
    assert description.names == {"rest": "data.example.org"}
    assert description.overrides == {
        "ifdd_ts_ingest_network": "n",
        "ifdd_wf_git_branch": "main",
        "ifdd_wf_docker_mode": "dind",
        "ifdd_ts_api_max_rows": "5",
        "ifdd_nginx_image": "nginx:1",
    }


@pytest.mark.parametrize(
    ("text", "message"),
    [
        ("", "docs/examples/ has descriptions to copy"),
        ("services: {}\n", "docs/examples/ has descriptions to copy"),
        ("services: proxy\n", "must be a mapping"),
        ("services: {proxy: {settings: [a]}}\n", "services.proxy.settings must be a mapping"),
        ("services: {proxy: {settings: {host: a.b}}}\n", "write services.proxy.host"),
        (
            "services: {proxy: {settings: {ifdd_proxy_network: a}}}\n",
            "write the name without ifdd_proxy_",
        ),
        ("services: {proxy: {git: local}}\n", "services.proxy: unknown keys: git"),
        (services(*CORE, wf="git: none"), "services.wf.git must be one of"),
        (
            services(*CORE, "type", "unit", "ts-api", ts="settings: {api_max_rows: 5}"),
            "write services.ts-api.settings.max_rows",
        ),
        (services("keycloak"), "proxy"),
        (services("schema"), "proxy"),
    ],
)
def test_wrong_blocks_say_what_to_write(read, text, message):
    assert message in error(read, text)


def test_a_misspelt_setting_names_the_similar_one(read):
    message = error(compiler.compile_description, read(services(ts="settings: {retntion: 1y}")))
    assert "services.ts.settings.retntion: no such variable; did you mean retention?" in message
    message = error(
        compiler.compile_description, read(services() + "overrides: {ifdd_nginx_imag: a}\n")
    )
    assert "overrides.ifdd_nginx_imag: no such variable; did you mean ifdd_nginx_image?" in message


def test_a_choice_takes_the_selected_entry(read):
    result = compiler.compile_description(read(services(wf="settings: {docker_mode: dind}")))
    assert result.values["ifdd_wf_docker_mode"] == ["dind", "socket"]
    message = error(
        compiler.compile_description, read(services(wf="settings: {docker_mode: podman}"))
    )
    assert "services.wf.settings.docker_mode: must be one of" in message


def test_services_that_use_be_run_without_it_and_say_so(read):
    description = read(services("proxy", "keycloak", "ts", "wf", "lab"))
    notes = [n for n in compiler.compile_description(description).warnings if "uses be" in n]
    assert [note.split()[0] for note in notes] == ["ts", "wf", "lab"]
    external = read(
        services("proxy", "keycloak", "ts", be="external: true, host: data.example.org")
        + "hosts: {suffix: demo.test}\n"
    )
    assert not [n for n in compiler.compile_description(external).warnings if "uses be" in n]


def test_a_value_for_an_absent_service_is_a_note(read):
    description = read(services(*CORE) + "overrides: {ifdd_ts_retention: 1y}\n")
    (note,) = compiler.compile_description(description).warnings
    assert note.startswith("overrides.ifdd_ts_retention: ts is not among the services")


def test_every_variable_has_at_most_one_owner():
    assert owner("ifdd_ts_api_max_rows") == "ts-api"
    assert owner("ifdd_ts_retention") == "ts"
    assert owner("ifdd_nginx_image") not in SERVICES
