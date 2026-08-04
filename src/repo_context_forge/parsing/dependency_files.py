"""Pure parsers for static dependency declarations and infrastructure metadata."""

import ast
import configparser
import json
import re
import tomllib
from collections.abc import Iterable
from dataclasses import dataclass, field
from pathlib import PurePosixPath
from typing import Literal

import yaml

from repo_context_forge.models import (
    DependencyParseFailure,
    DependencyScope,
    DependencySourceKind,
    ExternalDependency,
)

_REQUIREMENT = re.compile(r"^([A-Za-z0-9][A-Za-z0-9._-]*)(\[[^]]+\])?(.*)$")


@dataclass(frozen=True, slots=True)
class RequirementReference:
    relative_path: str
    line_number: int
    target: str
    constraint: bool


@dataclass(frozen=True, slots=True)
class InfrastructureSignal:
    kind: Literal[
        "docker_image",
        "docker_stage",
        "port",
        "entrypoint",
        "command",
        "compose_service",
        "compose_dependency",
        "compose_volume",
        "environment_name",
        "build_context",
    ]
    value: str
    relative_path: str
    line_number: int | None = None


@dataclass(slots=True)
class ParsedDependencyFile:
    dependencies: list[ExternalDependency] = field(default_factory=list)
    references: list[RequirementReference] = field(default_factory=list)
    failures: list[DependencyParseFailure] = field(default_factory=list)
    infrastructure: list[InfrastructureSignal] = field(default_factory=list)


def normalize_dependency_name(name: str) -> str:
    """Normalize a package name using PEP 503-compatible separators."""
    return re.sub(r"[-_.]+", "-", name).lower()


def parse_dependency_file(relative_path: str, content: str) -> ParsedDependencyFile:
    """Parse one known manifest without evaluating or executing it."""
    name = PurePosixPath(relative_path).name
    try:
        if name == "pyproject.toml":
            return _parse_pyproject(relative_path, content)
        if name == "setup.cfg":
            return _parse_setup_cfg(relative_path, content)
        if name == "setup.py":
            return _parse_setup_py(relative_path, content)
        if name == "package.json":
            return _parse_package_json(relative_path, content)
        if name == "Dockerfile":
            return _parse_dockerfile(relative_path, content)
        if name in {"docker-compose.yml", "docker-compose.yaml", "compose.yml", "compose.yaml"}:
            return _parse_compose(relative_path, content)
        if name.endswith(".txt"):
            return _parse_requirements(relative_path, content)
    except (
        tomllib.TOMLDecodeError,
        json.JSONDecodeError,
        configparser.Error,
        yaml.YAMLError,
    ) as exc:
        return ParsedDependencyFile(
            failures=[DependencyParseFailure(relative_path=relative_path, message=_safe_error(exc))]
        )
    return ParsedDependencyFile()


def _dependency(
    declaration: str,
    scope: DependencyScope,
    source_kind: DependencySourceKind,
    relative_path: str,
    line_number: int | None = None,
    group: str | None = None,
) -> ExternalDependency | None:
    value = declaration.strip()
    match = _REQUIREMENT.match(value)
    if not match:
        return None
    name, extras, remainder = match.groups()
    specifier = f"{extras or ''}{remainder}".strip() or None
    return ExternalDependency(
        name=name,
        normalized_name=normalize_dependency_name(name),
        version_specifier=specifier,
        scope=scope,
        source_kind=source_kind,
        relative_path=relative_path,
        line_number=line_number,
        group=group,
    )


def _scope(group: str, default: DependencyScope = "optional") -> DependencyScope:
    lowered = group.lower()
    if lowered in {"dev", "development"}:
        return "development"
    if lowered in {"test", "tests", "testing"}:
        return "test"
    if lowered in {"build", "build-system"}:
        return "build"
    return default


def _parse_pyproject(path: str, content: str) -> ParsedDependencyFile:
    data = tomllib.loads(content)
    result = ParsedDependencyFile()
    project = data.get("project", {})
    if isinstance(project, dict):
        _append_sequence(result, project.get("dependencies"), "runtime", "pyproject", path)
        optional = project.get("optional-dependencies", {})
        if isinstance(optional, dict):
            for group, values in optional.items():
                _append_sequence(result, values, _scope(str(group)), "pyproject", path, str(group))
        if project.get("dynamic") and "dependencies" in project.get("dynamic", []):
            result.failures.append(
                DependencyParseFailure(
                    relative_path=path,
                    message="dynamic project dependencies are not statically available",
                )
            )
    groups = data.get("dependency-groups", {})
    if isinstance(groups, dict):
        for group, values in groups.items():
            _append_sequence(result, values, _scope(str(group)), "pyproject", path, str(group))
    build = data.get("build-system", {})
    if isinstance(build, dict):
        _append_sequence(result, build.get("requires"), "build", "pyproject", path, "build-system")
    tool = data.get("tool", {})
    poetry = tool.get("poetry", {}) if isinstance(tool, dict) else {}
    if isinstance(poetry, dict):
        _append_poetry_table(result, poetry.get("dependencies"), "runtime", path)
        poetry_groups = poetry.get("group", {})
        if isinstance(poetry_groups, dict):
            for group, table in poetry_groups.items():
                dependencies = table.get("dependencies") if isinstance(table, dict) else None
                _append_poetry_table(result, dependencies, _scope(str(group)), path, str(group))
    return result


def _append_sequence(
    result: ParsedDependencyFile,
    values: object,
    scope: DependencyScope,
    kind: DependencySourceKind,
    path: str,
    group: str | None = None,
) -> None:
    if not isinstance(values, list):
        return
    for value in values:
        if isinstance(value, str) and (item := _dependency(value, scope, kind, path, group=group)):
            result.dependencies.append(item)


def _append_poetry_table(
    result: ParsedDependencyFile,
    values: object,
    scope: DependencyScope,
    path: str,
    group: str | None = None,
) -> None:
    if not isinstance(values, dict):
        return
    for name, value in values.items():
        if str(name).lower() == "python":
            continue
        specifier = value if isinstance(value, str) else None
        if isinstance(value, dict):
            specifier = str(value.get("version")) if value.get("version") is not None else None
        result.dependencies.append(
            ExternalDependency(
                name=str(name),
                normalized_name=normalize_dependency_name(str(name)),
                version_specifier=specifier,
                scope=scope,
                source_kind="pyproject",
                relative_path=path,
                group=group,
            )
        )


def _parse_requirements(path: str, content: str) -> ParsedDependencyFile:
    result = ParsedDependencyFile()
    scope: DependencyScope = _scope(
        PurePosixPath(path).stem.removeprefix("requirements-"), "runtime"
    )
    for number, raw in enumerate(content.splitlines(), 1):
        line = raw.strip()
        if not line or line.startswith("#"):
            continue
        include = re.match(r"^(?:-r|--requirement)\s+(.+)$", line)
        constraint = re.match(r"^(?:-c|--constraint)\s+(.+)$", line)
        if include or constraint:
            selected = include or constraint
            assert selected is not None
            result.references.append(
                RequirementReference(
                    path, number, selected.group(1).strip(), constraint is not None
                )
            )
            continue
        if line.startswith("-") or line.startswith(("git+", "http://", "https://")):
            continue
        declaration = line.split(" #", 1)[0]
        item = _dependency(declaration, scope, "requirements", path, number)
        if item is not None:
            result.dependencies.append(item)
    return result


def _parse_setup_cfg(path: str, content: str) -> ParsedDependencyFile:
    parser = configparser.ConfigParser(interpolation=None)
    parser.read_string(content)
    result = ParsedDependencyFile()
    if parser.has_option("options", "install_requires"):
        _append_lines(
            result, parser.get("options", "install_requires"), "runtime", "setup_cfg", path
        )
    if parser.has_section("options.extras_require"):
        for group, value in parser.items("options.extras_require"):
            _append_lines(result, value, _scope(group), "setup_cfg", path, group)
    return result


def _append_lines(
    result: ParsedDependencyFile,
    value: str,
    scope: DependencyScope,
    kind: DependencySourceKind,
    path: str,
    group: str | None = None,
) -> None:
    for declaration in value.splitlines():
        if item := _dependency(declaration, scope, kind, path, group=group):
            result.dependencies.append(item)


def _parse_setup_py(path: str, content: str) -> ParsedDependencyFile:
    try:
        tree = ast.parse(content, filename=path)
    except SyntaxError as exc:
        return ParsedDependencyFile(
            failures=[
                DependencyParseFailure(
                    relative_path=path, line_number=exc.lineno, message="setup.py cannot be parsed"
                )
            ]
        )
    result = ParsedDependencyFile()
    setup_calls = [
        node
        for node in ast.walk(tree)
        if isinstance(node, ast.Call) and _call_name(node.func) == "setup"
    ]
    for call in setup_calls:
        for keyword in call.keywords:
            if keyword.arg == "install_requires":
                values = _literal_strings(keyword.value)
                if values is None:
                    result.failures.append(
                        DependencyParseFailure(
                            relative_path=path,
                            line_number=keyword.value.lineno,
                            message="dynamic install_requires is unsupported",
                        )
                    )
                else:
                    _append_sequence(result, values, "runtime", "setup_py", path)
            elif keyword.arg == "extras_require":
                try:
                    extras = ast.literal_eval(keyword.value)
                except (ValueError, TypeError):
                    extras = None
                if not isinstance(extras, dict):
                    result.failures.append(
                        DependencyParseFailure(
                            relative_path=path,
                            line_number=keyword.value.lineno,
                            message="dynamic extras_require is unsupported",
                        )
                    )
                    continue
                for group, values in extras.items():
                    _append_sequence(
                        result, values, _scope(str(group)), "setup_py", path, str(group)
                    )
    return result


def _literal_strings(node: ast.AST) -> list[str] | None:
    try:
        value = ast.literal_eval(node)
    except (ValueError, TypeError):
        return None
    return (
        value if isinstance(value, list) and all(isinstance(item, str) for item in value) else None
    )


def _call_name(node: ast.expr) -> str:
    return (
        node.id
        if isinstance(node, ast.Name)
        else node.attr
        if isinstance(node, ast.Attribute)
        else ""
    )


def _parse_package_json(path: str, content: str) -> ParsedDependencyFile:
    data = json.loads(content)
    result = ParsedDependencyFile()
    sections: dict[str, DependencyScope] = {
        "dependencies": "runtime",
        "devDependencies": "development",
        "peerDependencies": "optional",
        "optionalDependencies": "optional",
    }
    if not isinstance(data, dict):
        return result
    for section, scope in sections.items():
        values = data.get(section)
        if not isinstance(values, dict):
            continue
        for name, version in values.items():
            result.dependencies.append(
                ExternalDependency(
                    name=str(name),
                    normalized_name=normalize_dependency_name(str(name)),
                    version_specifier=str(version),
                    scope=scope,
                    source_kind="package_json",
                    relative_path=path,
                    group=section,
                )
            )
    return result


def _parse_dockerfile(path: str, content: str) -> ParsedDependencyFile:
    result = ParsedDependencyFile()
    for number, raw in enumerate(content.splitlines(), 1):
        line = raw.strip()
        if not line or line.startswith("#"):
            continue
        command, _, value = line.partition(" ")
        upper = command.upper()
        if upper == "FROM":
            parts = value.split()
            image = parts[0] if parts and parts[0].startswith("--platform=") is False else parts[1]
            result.infrastructure.append(InfrastructureSignal("docker_image", image, path, number))
            if " AS " in f" {value.upper()} ":
                result.infrastructure.append(
                    InfrastructureSignal("docker_stage", parts[-1], path, number)
                )
        elif upper == "EXPOSE":
            for port in value.split():
                result.infrastructure.append(InfrastructureSignal("port", port, path, number))
        elif upper in {"ENTRYPOINT", "CMD"}:
            signal_kind: Literal["entrypoint", "command"] = (
                "entrypoint" if upper == "ENTRYPOINT" else "command"
            )
            result.infrastructure.append(
                InfrastructureSignal(signal_kind, value[:300], path, number)
            )
    return result


def _parse_compose(path: str, content: str) -> ParsedDependencyFile:
    data = yaml.safe_load(content)
    result = ParsedDependencyFile()
    if not isinstance(data, dict):
        return result
    services = data.get("services", {})
    if isinstance(services, dict):
        for service_name in sorted(str(name) for name in services):
            service = services.get(service_name)
            if not isinstance(service, dict):
                continue
            result.infrastructure.append(
                InfrastructureSignal("compose_service", service_name, path)
            )
            if isinstance(service.get("image"), str):
                result.infrastructure.append(
                    InfrastructureSignal("docker_image", service["image"], path)
                )
            build = service.get("build")
            context = (
                build
                if isinstance(build, str)
                else build.get("context")
                if isinstance(build, dict)
                else None
            )
            if isinstance(context, str):
                result.infrastructure.append(InfrastructureSignal("build_context", context, path))
            depends = service.get("depends_on", [])
            names = (
                depends
                if isinstance(depends, list)
                else list(depends)
                if isinstance(depends, dict)
                else []
            )
            for dependency in names:
                result.infrastructure.append(
                    InfrastructureSignal("compose_dependency", str(dependency), path)
                )
            for port in (
                service.get("ports", []) if isinstance(service.get("ports", []), list) else []
            ):
                result.infrastructure.append(InfrastructureSignal("port", str(port), path))
            environment = service.get("environment", {})
            environment_names: Iterable[str]
            if isinstance(environment, dict):
                environment_names = (str(name) for name in environment)
            elif isinstance(environment, list):
                environment_names = (str(item).split("=", 1)[0] for item in environment)
            else:
                environment_names = []
            for env_name in environment_names:
                result.infrastructure.append(
                    InfrastructureSignal("environment_name", str(env_name), path)
                )
    volumes = data.get("volumes", {})
    if isinstance(volumes, dict):
        for volume in volumes:
            result.infrastructure.append(InfrastructureSignal("compose_volume", str(volume), path))
    return result


def _safe_error(exc: Exception) -> str:
    if isinstance(exc, tomllib.TOMLDecodeError):
        return "TOML dependency file is malformed"
    if isinstance(exc, json.JSONDecodeError):
        return "JSON dependency file is malformed"
    if isinstance(exc, configparser.Error):
        return "INI dependency file is malformed"
    return "YAML infrastructure file is malformed"
