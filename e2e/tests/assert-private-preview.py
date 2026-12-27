#!/usr/bin/env python3
"""Fail-closed private-preview checks for parsed YAML resources."""

import sys

try:
    import yaml
    from yaml.constructor import ConstructorError
    from yaml.nodes import MappingNode
    from yaml.resolver import BaseResolver
except ImportError:
    print("Python PyYAML is required for private-preview validation", file=sys.stderr)
    sys.exit(2)

FORBIDDEN_KINDS = {
    "Ingress",
    "Gateway",
    "HTTPRoute",
    "ProxySettingsPolicy",
    "PersistentVolumeClaim",
}
FORBIDDEN_VOLUME_KEYS = {
    "persistentVolumeClaim",
    "claimName",
    "volumeClaimTemplates",
}


class UniqueKeyLoader(yaml.SafeLoader):
    """SafeLoader that also rejects ambiguous duplicate mapping keys."""


def construct_unique_mapping(loader, node, deep=False):
    if not isinstance(node, MappingNode):
        raise ConstructorError(
            None, None, f"expected a mapping node, found {node.id}", node.start_mark
        )

    # Resolve standard YAML merge keys before checking the effective mapping.
    # Overrides that produce duplicate keys are rejected conservatively.
    loader.flatten_mapping(node)
    mapping = {}
    for key_node, value_node in node.value:
        key = loader.construct_object(key_node, deep=deep)
        try:
            hash(key)
        except TypeError as error:
            raise ConstructorError(
                "while constructing a mapping",
                node.start_mark,
                "found an unhashable key",
                key_node.start_mark,
            ) from error
        if key in mapping:
            raise ConstructorError(
                "while constructing a mapping",
                node.start_mark,
                f"found duplicate key {key!r}",
                key_node.start_mark,
            )
        mapping[key] = loader.construct_object(value_node, deep=deep)
    return mapping


UniqueKeyLoader.add_constructor(
    BaseResolver.DEFAULT_MAPPING_TAG, construct_unique_mapping
)


class Rejected(Exception):
    pass


def reject(path, message):
    raise Rejected(f"{path}: {message}")


def validate_node(node, path, seen):
    if isinstance(node, dict):
        identity = id(node)
        if identity in seen:
            return
        seen.add(identity)

        if "kind" in node:
            kind = node["kind"]
            if not isinstance(kind, str):
                reject(f"{path}.kind", "kind must be a string")
            if kind in FORBIDDEN_KINDS:
                reject(f"{path}.kind", f"forbidden private-preview kind: {kind}")

        if node.get("kind") == "Service":
            if "spec" in node and not isinstance(node["spec"], dict):
                reject(f"{path}.spec", "Service spec must be a mapping")
            spec = node.get("spec", {})
            if "type" in spec and spec["type"] != "ClusterIP":
                reject(
                    f"{path}.spec.type",
                    f"private-preview Service must be ClusterIP, found: {spec['type']!r}",
                )

        for key, value in node.items():
            if key in FORBIDDEN_VOLUME_KEYS:
                reject(f"{path}.{key}", "persistent volume usage is forbidden")
            validate_node(value, f"{path}.{key}", seen)
    elif isinstance(node, list):
        identity = id(node)
        if identity in seen:
            return
        seen.add(identity)
        for index, value in enumerate(node):
            validate_node(value, f"{path}[{index}]", seen)


def main():
    if len(sys.argv) != 2:
        print(f"usage: {sys.argv[0]} RENDERED_MANIFEST", file=sys.stderr)
        return 2

    filename = sys.argv[1]
    try:
        with open(filename, encoding="utf-8") as stream:
            documents = list(yaml.load_all(stream, Loader=UniqueKeyLoader))
        for index, document in enumerate(documents):
            if document is None:
                continue
            if not isinstance(document, (dict, list)):
                reject(f"document[{index}]", "resource document must be a mapping")
            validate_node(document, f"document[{index}]", set())
    except Rejected as error:
        print(f"{filename}: {error}", file=sys.stderr)
        return 1
    except (OSError, UnicodeError, yaml.YAMLError, RecursionError) as error:
        # Do not echo parser excerpts: input files can contain sensitive data.
        print(
            f"{filename}: invalid, ambiguous, or unsupported YAML "
            f"({type(error).__name__})",
            file=sys.stderr,
        )
        return 1

    return 0


if __name__ == "__main__":
    sys.exit(main())
