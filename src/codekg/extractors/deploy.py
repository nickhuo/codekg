import re
from pathlib import Path

import yaml

from codekg.extractors.java_source import line_of
from codekg.ingest.workspace import Workspace
from codekg.models.delta import DeltaBuilder, GraphDelta
from codekg.models.schema import EdgeType, Evidence, NodeType, Plane

FROM_RE = re.compile(r"^\s*FROM\s+([^\s]+)", re.IGNORECASE | re.MULTILINE)
ENV_RE = re.compile(r"^\s*ENV\s+([A-Z][A-Z0-9_]+)(?:=|\s+)(.*)$", re.MULTILINE)
EXPOSE_RE = re.compile(r"^\s*EXPOSE\s+([0-9/tcpudp\s]+)$", re.IGNORECASE | re.MULTILINE)
INFRA_KINDS = {
    "mysql": "mysql",
    "mariadb": "mariadb",
    "postgres": "postgresql",
    "redis": "redis",
    "kafka": "kafka",
    "zookeeper": "zookeeper",
    "elasticsearch": "elasticsearch",
    "nginx": "nginx",
    "jetty": "jetty",
    "tomcat": "tomcat",
}


def extract_deploy(ws: Workspace) -> GraphDelta:
    builder = DeltaBuilder("deploy_manifest_extractor")
    for repo in ws.repos:
        for dockerfile in ws.find_files(repo, "Dockerfile*"):
            scan_dockerfile(ws, repo, dockerfile, builder)
        for compose_file in [*ws.find_files(repo, "*compose*.yml"), *ws.find_files(repo, "*compose*.yaml")]:
            scan_compose(ws, repo, compose_file, builder)
    return builder.delta


def scan_dockerfile(ws: Workspace, repo: str, dockerfile: Path, builder: DeltaBuilder) -> None:
    text = dockerfile.read_text(encoding="utf-8")
    rel = ws.rel_path(repo, dockerfile)
    image_name = repo if dockerfile.parent == ws.repo_path(repo) else f"{repo}/{dockerfile.parent.name}"
    evidence = Evidence(repo=repo, file_path=rel)
    image_id = builder.node(
        f"art:docker:{image_name}",
        NodeType.ARTIFACT,
        "docker_image",
        Plane.BUILD,
        image_name,
        evidence,
        {
            "repo": repo,
            "dockerfile": rel,
            "base_images": FROM_RE.findall(text),
            "exposed_ports": [port for line in EXPOSE_RE.findall(text) for port in line.split()],
        },
    )
    builder.edge(f"repo:{repo}", EdgeType.BUILDS, image_id, Plane.CROSS_PLANE, [evidence])
    for match in ENV_RE.finditer(text):
        env_evidence = Evidence(repo=repo, file_path=rel, line_start=line_of(text, match.start()))
        default = match.group(2).strip().strip('"')
        env_id = env_node(builder, match.group(1), env_evidence, {"default": default})
        builder.edge(env_id, EdgeType.CONFIGURES, image_id, Plane.CROSS_PLANE, [env_evidence])


def scan_compose(ws: Workspace, repo: str, compose_file: Path, builder: DeltaBuilder) -> None:
    services = yaml.safe_load(compose_file.read_text(encoding="utf-8"))["services"]
    evidence = Evidence(repo=repo, file_path=ws.rel_path(repo, compose_file))
    service_ids: dict[str, str] = {}
    for name, service in services.items():
        image = service.get("image") or ""
        infra_kind = next((kind for word, kind in INFRA_KINDS.items() if word in f"{name} {image}".lower()), None)
        service_ids[name] = builder.node(
            f"{'infra' if infra_kind else 'svc'}:{repo}:{name}",
            NodeType.INFRA_DEPENDENCY if infra_kind else NodeType.RUNTIME_SERVICE,
            infra_kind or "compose_service",
            Plane.DEPLOY,
            name,
            evidence,
            {"image": image, "ports": service.get("ports", [])},
        )
        builder.edge(f"repo:{repo}", EdgeType.CONTAINS, service_ids[name], Plane.CROSS_PLANE, [evidence])
        if image and not infra_kind:
            image_name = image.split(":")[0]
            image_id = builder.node(
                f"art:docker:{image_name}",
                NodeType.ARTIFACT,
                "docker_image",
                Plane.BUILD,
                image_name,
                evidence,
                {"image_ref": image},
            )
            builder.edge(service_ids[name], EdgeType.RUNS, image_id, Plane.CROSS_PLANE, [evidence])
        for setting in service.get("environment") or []:
            env_id = env_node(builder, setting.split("=", 1)[0], evidence)
            builder.edge(env_id, EdgeType.CONFIGURES, service_ids[name], Plane.DEPLOY, [evidence])
    for name, service in services.items():
        for dependency in service.get("depends_on") or []:
            builder.edge(service_ids[name], EdgeType.DEPENDS_ON, service_ids[dependency], Plane.DEPLOY, [evidence])


def env_node(
    builder: DeltaBuilder, name: str, evidence: Evidence, properties: dict[str, str] | None = None
) -> str:
    return builder.node(f"cfg:{name}", NodeType.CONFIG_ITEM, "env_var", Plane.DEPLOY, name, evidence, properties)
