"""Pure dependency parser coverage."""

from repo_context_forge.parsing import parse_dependency_file


def test_pyproject_supports_pep621_groups_poetry_and_build() -> None:
    parsed = parse_dependency_file(
        "pyproject.toml",
        """
[project]
dependencies = ["requests>=2", "pydantic==2.8.0"]
[project.optional-dependencies]
test = ["pytest>=8"]
[dependency-groups]
dev = ["ruff>=0.5"]
[build-system]
requires = ["hatchling>=1"]
[tool.poetry.dependencies]
redis = "^5"
[tool.poetry.group.dev.dependencies]
mypy = "^1.10"
""",
    )
    by_name = {item.name: item for item in parsed.dependencies}
    assert by_name["requests"].version_specifier == ">=2"
    assert by_name["pytest"].scope == "test"
    assert by_name["ruff"].scope == "development"
    assert by_name["hatchling"].scope == "build"
    assert by_name["redis"].version_specifier == "^5"
    assert by_name["mypy"].scope == "development"


def test_dynamic_pyproject_and_malformed_toml_are_reported() -> None:
    dynamic = parse_dependency_file(
        "pyproject.toml", '[project]\nname="x"\ndynamic=["dependencies"]\n'
    )
    malformed = parse_dependency_file("pyproject.toml", "[project\n")
    assert "dynamic" in dynamic.failures[0].message
    assert malformed.failures[0].message == "TOML dependency file is malformed"


def test_requirements_records_packages_and_safe_references() -> None:
    parsed = parse_dependency_file(
        "requirements-dev.txt",
        """
# comment
requests[security]>=2; python_version >= "3.12"
-r requirements-base.txt
-c constraints.txt
--index-url https://example.invalid
""",
    )
    assert parsed.dependencies[0].name == "requests"
    assert parsed.dependencies[0].scope == "development"
    assert "python_version" in (parsed.dependencies[0].version_specifier or "")
    assert [(item.target, item.constraint) for item in parsed.references] == [
        ("requirements-base.txt", False),
        ("constraints.txt", True),
    ]


def test_setup_cfg_and_setup_py_are_static_only() -> None:
    cfg = parse_dependency_file(
        "setup.cfg",
        "[options]\ninstall_requires =\n requests>=2\n[options.extras_require]\ntest =\n pytest\n",
    )
    setup = parse_dependency_file(
        "setup.py",
        "from setuptools import setup\n"
        "setup(install_requires=['redis>=5'], extras_require={'dev': ['ruff']})\n",
    )
    dynamic = parse_dependency_file(
        "setup.py", "from setuptools import setup\nsetup(install_requires=get_deps())\n"
    )
    assert [item.name for item in cfg.dependencies] == ["requests", "pytest"]
    assert [item.name for item in setup.dependencies] == ["redis", "ruff"]
    assert "dynamic install_requires" in dynamic.failures[0].message


def test_package_json_and_malformed_json() -> None:
    parsed = parse_dependency_file(
        "package.json",
        '{"dependencies":{"react":"^18"},"devDependencies":{"vitest":"^2"},'
        '"optionalDependencies":{"fsevents":"*"},"peerDependencies":{"typescript":">=5"}}',
    )
    assert {(item.name, item.scope) for item in parsed.dependencies} == {
        ("react", "runtime"),
        ("vitest", "development"),
        ("fsevents", "optional"),
        ("typescript", "optional"),
    }
    assert parse_dependency_file("package.json", "{").failures


def test_docker_and_compose_extract_names_without_environment_values() -> None:
    docker = parse_dependency_file(
        "Dockerfile",
        'FROM python:3.12 AS build\nFROM gcr.io/distroless/python3\nEXPOSE 8000\nCMD ["app"]\n',
    )
    compose = parse_dependency_file(
        "compose.yml",
        """
services:
  api:
    image: redis:7
    depends_on: [db]
    environment:
      DATABASE_URL: secret-value
  db:
    image: postgres:16
volumes:
  data: {}
""",
    )
    assert [item.value for item in docker.infrastructure if item.kind == "docker_image"] == [
        "python:3.12",
        "gcr.io/distroless/python3",
    ]
    evidence = " ".join(item.value for item in compose.infrastructure)
    assert "DATABASE_URL" in evidence
    assert "secret-value" not in evidence
    assert parse_dependency_file("compose.yml", "services: [").failures
