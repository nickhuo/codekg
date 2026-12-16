import re
from dataclasses import dataclass
from pathlib import Path

from codekg.ingest.workspace import Workspace

STRING_CONSTANT_RE = re.compile(r"\bString\s+([A-Z][A-Z0-9_]*)\s*=\s*([^;]+);")
EXPRESSION_TOKEN_RE = re.compile(r'"((?:[^"\\]|\\.)*)"|([A-Za-z_][\w.]*)')
TYPE_DECLARATION_RE = re.compile(r"\b(?:interface|class)\s+(\w+)\b(?:\s*<[^{]*?>)?([^{;]*)\{")
TYPE_NAME_RE = re.compile(r"\b([A-Z]\w*)\b")
GENERIC_ARGUMENTS_RE = re.compile(r"<[^<>]*>")


@dataclass(frozen=True)
class JavaFile:
    repo: str
    rel_path: str
    path: Path
    text: str


@dataclass(frozen=True)
class JavaIndex:
    files: list[JavaFile]
    constants: dict[str, dict[str, str]]
    supertypes: dict[str, set[str]]

    def resolve_string(self, expression: str, class_name: str, seen: frozenset[str] = frozenset()) -> str | None:
        leftover = EXPRESSION_TOKEN_RE.sub("", expression).replace("+", "").strip()
        if leftover:
            return None
        parts: list[str] = []
        for literal, name in EXPRESSION_TOKEN_RE.findall(expression):
            if not name:
                parts.append(literal)
                continue
            owner, _, field = name.rpartition(".")
            key = f"{owner or class_name}.{field}"
            if key in seen:
                return None
            raw = self.constants.get(owner or class_name, {}).get(field)
            if raw is None and not owner:
                candidates = {c[field] for c in self.constants.values() if field in c}
                raw = candidates.pop() if len(candidates) == 1 else None
            if raw is None:
                return None
            value = self.resolve_string(raw, owner or class_name, seen | {key})
            if value is None:
                return None
            parts.append(value)
        return "".join(parts)

    def ancestors(self, type_name: str) -> set[str]:
        found: set[str] = set()
        pending = list(self.supertypes.get(type_name, ()))
        while pending:
            current = pending.pop()
            if current in found:
                continue
            found.add(current)
            pending.extend(self.supertypes.get(current, ()))
        return found


def load_java_index(ws: Workspace) -> JavaIndex:
    files: list[JavaFile] = []
    constants: dict[str, dict[str, str]] = {}
    supertypes: dict[str, set[str]] = {}
    for repo_name in ws.repos:
        for path in ws.find_files(repo_name, "*.java"):
            rel = ws.rel_path(repo_name, path)
            if "/src/main/java/" not in f"/{rel}":
                continue
            text = path.read_text(encoding="utf-8", errors="ignore")
            files.append(JavaFile(repo=repo_name, rel_path=rel, path=path, text=text))
            constants.setdefault(path.stem, {}).update(
                {m.group(1): m.group(2).strip() for m in STRING_CONSTANT_RE.finditer(text)}
            )
            for match in TYPE_DECLARATION_RE.finditer(text):
                header = GENERIC_ARGUMENTS_RE.sub("", GENERIC_ARGUMENTS_RE.sub("", match.group(2)))
                supertypes.setdefault(match.group(1), set()).update(TYPE_NAME_RE.findall(header))
    return JavaIndex(files=files, constants=constants, supertypes=supertypes)


def line_of(text: str, offset: int) -> int:
    return text.count("\n", 0, offset) + 1
