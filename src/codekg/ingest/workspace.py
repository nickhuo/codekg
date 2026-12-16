import subprocess
from dataclasses import dataclass
from pathlib import Path

import yaml


@dataclass(frozen=True)
class RepoSpec:
    name: str
    url: str
    commit: str


@dataclass(frozen=True)
class Workspace:
    root: Path
    output_dir: Path
    repos: dict[str, RepoSpec]

    def repo_path(self, repo_name: str) -> Path:
        return self.root / repo_name

    def find_files(self, repo_name: str, pattern: str) -> list[Path]:
        base = self.repo_path(repo_name)
        if not base.exists():
            return []
        return sorted(
            p for p in base.rglob(pattern) if p.is_file() and ".git" not in p.parts
        )

    def rel_path(self, repo_name: str, file_path: Path) -> str:
        return file_path.relative_to(self.repo_path(repo_name)).as_posix()


def load_workspace(config_path: Path = Path("repos.yaml")) -> Workspace:
    data = yaml.safe_load(config_path.read_text(encoding="utf-8"))
    repos = {r["name"]: RepoSpec(**r) for r in data["repos"]}
    return Workspace(
        root=Path(data["workspace_dir"]),
        output_dir=Path(data["output_dir"]),
        repos=repos,
    )


def run_git(args: list[str], cwd: Path) -> str:
    res = subprocess.run(
        ["git", *args], cwd=cwd, check=True, capture_output=True, text=True
    )
    return res.stdout.strip()


def sync_workspace(ws: Workspace) -> None:
    """Clone repositories and check out exact pinned commits."""
    ws.root.mkdir(parents=True, exist_ok=True)
    for spec in ws.repos.values():
        target = ws.repo_path(spec.name)
        if not target.exists():
            subprocess.run(
                ["git", "clone", "--filter=blob:none", spec.url, str(target)],
                check=True,
            )
        current = run_git(["rev-parse", "HEAD"], cwd=target)
        if current != spec.commit:
            run_git(["fetch", "origin", spec.commit], cwd=target)
            run_git(["checkout", "--detach", spec.commit], cwd=target)
        verified = run_git(["rev-parse", "HEAD"], cwd=target)
        if verified != spec.commit:
            raise RuntimeError(f"{spec.name}: expected {spec.commit}, got {verified}")
