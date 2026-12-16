from codekg.models.schema import describe_edge_rules


def edge_rules_section() -> str:
    return f"""### Edge types (closed set, see docs/edge-types.md)
{describe_edge_rules()}

- Use only these types. The merger drops any edge whose source and target node types or required properties do not match a row above.
- Edge `id` is `<source>--<TYPE>--><target>`.
- Use `RELATES_TO` only for a real relation that no other row fits, and say in `description` what it is and why no other type fits.
- Put refinements in edge `properties` instead of inventing types, e.g. `optional: true`, `enabled_by_default: false` for dependencies that are off unless configured.
- Every node, edge and patch cites Evidence(repo, file_path, line_start) that you read yourself.
"""
