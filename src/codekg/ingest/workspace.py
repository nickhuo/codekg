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
        return sorted(p for p in self.repo_path(repo_name).rglob(pattern) if p.is_file() and ".git" not in p.parts)

    def rel_path(self, repo_name: str, file_path: Path) -> str:
        return file_path.relative_to(self.repo_path(repo_name)).as_posix()


def load_workspace(config_path: Path) -> Workspace:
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
    ws.root.mkdir(parents=True, exist_ok=True)
    for spec in ws.repos.values():
        target = ws.repo_path(spec.name)
        if not target.exists():
            run_git(["clone", "--filter=blob:none", "--no-checkout", spec.url, spec.name], cwd=ws.root)
        if run_git(["rev-parse", "HEAD"], cwd=target) != spec.commit or not (target / ".git/index").exists():
            run_git(["fetch", "origin", spec.commit], cwd=target)
            run_git(["checkout", "--detach", spec.commit], cwd=target)
    check_pins(ws)


def check_pins(ws: Workspace) -> None:
    for spec in ws.repos.values():
        target = ws.repo_path(spec.name)
        if not target.exists():
            raise RuntimeError(f"{target} is missing. Run `codekg ingest`.")
        commit = run_git(["rev-parse", "HEAD"], cwd=target)
        if commit != spec.commit:
            raise RuntimeError(f"{spec.name} is at {commit}, not the pinned {spec.commit}. Run `codekg ingest`.")
        if run_git(["status", "--porcelain"], cwd=target):
            raise RuntimeError(f"{spec.name} has local changes, so results would not be reproducible.")
