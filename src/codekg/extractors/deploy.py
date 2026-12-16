import re
from pathlib import Path
import yaml

from codekg.extractors.base import BaseExtractor
from codekg.ingest.workspace import Workspace
from codekg.models.delta import GraphDelta
from codekg.models.schema import (
    Edge,
    EdgeType,
    Evidence,
    ExtractionMethod,
    Node,
    NodeType,
    Plane,
    Provenance,
)

_FROM_RE = re.compile(r'^\s*FROM\s+([^\s]+)', re.IGNORECASE | re.MULTILINE)
_ENV_RE = re.compile(r'^\s*ENV\s+([A-Z][A-Z0-9_]+)(?:=|\s+)(.*)$', re.MULTILINE)
_EXPOSE_RE = re.compile(r'^\s*EXPOSE\s+([0-9/tcpudp\s]+)$', re.IGNORECASE | re.MULTILINE)

_KNOWN_INFRA_KEYWORDS = {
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


def _infer_infra_kind(name: str, image: str = "") -> str | None:
    hay = f"{name} {image}".lower()
    for kw, kind in _KNOWN_INFRA_KEYWORDS.items():
        if kw in hay:
            return kind
    return None


def _normalize_image_id(image: str) -> str:
    clean = image.split(":")[0].strip()
    return f"art:docker:{clean}"


class DeployExtractor(BaseExtractor):
    """Extracts Dockerfiles, docker-compose services, Helm/K8s manifests, and key env vars."""

    name = "deploy_manifest_extractor"

    def extract(self, ws: Workspace) -> GraphDelta:
        nodes: list[Node] = []
        edges: list[Edge] = []

        for repo_name in ws.repos:
            repo_id = f"repo:{repo_name}"

            # 1. Dockerfiles
            for df in ws.find_files(repo_name, "Dockerfile*"):
                self._parse_dockerfile(ws, repo_name, repo_id, df, nodes, edges)

            # 2. docker-compose files
            compose_files = set(ws.find_files(repo_name, "*compose*.yml")) | set(
                ws.find_files(repo_name, "*compose*.yaml")
            )
            for cf in sorted(compose_files):
                self._parse_compose(ws, repo_name, repo_id, cf, nodes, edges)

            # 3. Helm Charts
            for chart_file in ws.find_files(repo_name, "Chart.yaml"):
                self._parse_helm_chart(ws, repo_name, repo_id, chart_file, nodes, edges)

            # 4. Kubernetes manifests (Deployment / StatefulSet / Service)
            for yml in sorted(
                set(ws.find_files(repo_name, "*.yml")) | set(ws.find_files(repo_name, "*.yaml"))
            ):
                if yml in compose_files or yml.name == "Chart.yaml":
                    continue
                if "/.github/" in f"/{ws.rel_path(repo_name, yml)}":
                    continue
                self._parse_k8s_manifest(ws, repo_name, repo_id, yml, nodes, edges)

        return GraphDelta(extractor=self.name, nodes=nodes, edges=edges)

    def _parse_dockerfile(
        self,
        ws: Workspace,
        repo_name: str,
        repo_id: str,
        df: Path,
        nodes: list[Node],
        edges: list[Edge],
    ) -> None:
        try:
            text = df.read_text(encoding="utf-8", errors="ignore")
        except OSError:
            return
        rel = ws.rel_path(repo_name, df)
        prov = Provenance(
            method=ExtractionMethod.DETERMINISTIC,
            extractor=self.name,
            evidence=[Evidence(repo=repo_name, file_path=rel)],
        )

        # Derive image name from parent directory
        parent_name = df.parent.name if df.parent != ws.repo_path(repo_name) else repo_name
        art_name = f"{repo_name}/{parent_name}" if parent_name != repo_name else repo_name
        art_id = f"art:docker:{art_name}"

        base_images = _FROM_RE.findall(text)
        exposed_ports = [p.strip() for m in _EXPOSE_RE.findall(text) for p in m.split()]

        nodes.append(
            Node(
                id=art_id,
                type=NodeType.ARTIFACT,
                kind="docker_image",
                plane=Plane.BUILD,
                name=art_name,
                properties={
                    "repo": repo_name,
                    "dockerfile": rel,
                    "base_images": base_images,
                    "exposed_ports": exposed_ports,
                },
                provenance=prov,
            )
        )
        edges.append(
            Edge(
                id=f"{repo_id}--{EdgeType.BUILDS.value}-->{art_id}",
                source=repo_id,
                target=art_id,
                type=EdgeType.BUILDS,
                plane=Plane.CROSS_PLANE,
                provenance=prov,
            )
        )

        for match in _ENV_RE.finditer(text):
            var_name = match.group(1)
            default_val = match.group(2).strip().strip('"')
            line_no = text.count("\n", 0, match.start()) + 1
            cfg_id = f"cfg:{var_name}"
            cfg_prov = Provenance(
                method=ExtractionMethod.DETERMINISTIC,
                extractor=self.name,
                evidence=[Evidence(repo=repo_name, file_path=rel, line_start=line_no)],
            )
            nodes.append(
                Node(
                    id=cfg_id,
                    type=NodeType.CONFIG_ITEM,
                    kind="env_var",
                    plane=Plane.DEPLOY,
                    name=var_name,
                    properties={"default": default_val},
                    provenance=cfg_prov,
                )
            )
            edges.append(
                Edge(
                    id=f"{cfg_id}--{EdgeType.CONFIGURES.value}-->{art_id}",
                    source=cfg_id,
                    target=art_id,
                    type=EdgeType.CONFIGURES,
                    plane=Plane.CROSS_PLANE,
                    provenance=cfg_prov,
                )
            )

    def _parse_compose(
        self,
        ws: Workspace,
        repo_name: str,
        repo_id: str,
        cf: Path,
        nodes: list[Node],
        edges: list[Edge],
    ) -> None:
        try:
            data = yaml.safe_load(cf.read_text(encoding="utf-8")) or {}
        except (yaml.YAMLError, OSError):
            return
        if not isinstance(data, dict):
            return
        services = data.get("services")
        if not isinstance(services, dict):
            return

        rel = ws.rel_path(repo_name, cf)
        prov = Provenance(
            method=ExtractionMethod.DETERMINISTIC,
            extractor=self.name,
            evidence=[Evidence(repo=repo_name, file_path=rel)],
        )

        svc_id_map: dict[str, str] = {}
        for svc_name, svc_cfg in services.items():
            if not isinstance(svc_cfg, dict):
                continue
            image = str(svc_cfg.get("image") or "")
            infra_kind = _infer_infra_kind(svc_name, image)
            if infra_kind:
                node_id = f"infra:{repo_name}:{svc_name}"
                svc_id_map[svc_name] = node_id
                nodes.append(
                    Node(
                        id=node_id,
                        type=NodeType.INFRA_DEPENDENCY,
                        kind=infra_kind,
                        plane=Plane.DEPLOY,
                        name=svc_name,
                        properties={"image": image, "ports": svc_cfg.get("ports", [])},
                        provenance=prov,
                    )
                )
            else:
                node_id = f"svc:{repo_name}:{svc_name}"
                svc_id_map[svc_name] = node_id
                nodes.append(
                    Node(
                        id=node_id,
                        type=NodeType.RUNTIME_SERVICE,
                        kind="compose_service",
                        plane=Plane.DEPLOY,
                        name=svc_name,
                        properties={"image": image, "ports": svc_cfg.get("ports", [])},
                        provenance=prov,
                    )
                )
            edges.append(
                Edge(
                    id=f"{repo_id}--{EdgeType.CONTAINS.value}-->{node_id}",
                    source=repo_id,
                    target=node_id,
                    type=EdgeType.CONTAINS,
                    plane=Plane.CROSS_PLANE,
                    provenance=prov,
                )
            )

            if image and not infra_kind:
                art_id = _normalize_image_id(image)
                nodes.append(
                    Node(
                        id=art_id,
                        type=NodeType.ARTIFACT,
                        kind="docker_image",
                        plane=Plane.BUILD,
                        name=image.split(":")[0],
                        properties={"image_ref": image},
                        provenance=prov,
                    )
                )
                edges.append(
                    Edge(
                        id=f"{node_id}--{EdgeType.RUNS.value}-->{art_id}",
                        source=node_id,
                        target=art_id,
                        type=EdgeType.RUNS,
                        plane=Plane.CROSS_PLANE,
                        provenance=prov,
                    )
                )

            # Environment variables
            env = svc_cfg.get("environment") or {}
            env_keys: list[str] = []
            if isinstance(env, dict):
                env_keys = [str(k) for k in env.keys()]
            elif isinstance(env, list):
                env_keys = [str(item).split("=", 1)[0] for item in env]

            for key in env_keys:
                if not key:
                    continue
                cfg_id = f"cfg:{key}"
                nodes.append(
                    Node(
                        id=cfg_id,
                        type=NodeType.CONFIG_ITEM,
                        kind="env_var",
                        plane=Plane.DEPLOY,
                        name=key,
                        provenance=prov,
                    )
                )
                edges.append(
                    Edge(
                        id=f"{cfg_id}--{EdgeType.CONFIGURES.value}-->{node_id}",
                        source=cfg_id,
                        target=node_id,
                        type=EdgeType.CONFIGURES,
                        plane=Plane.DEPLOY,
                        provenance=prov,
                    )
                )

        # Second pass: depends_on / links -> CONNECTS_TO
        for svc_name, svc_cfg in services.items():
            if not isinstance(svc_cfg, dict) or svc_name not in svc_id_map:
                continue
            src_id = svc_id_map[svc_name]
            deps = svc_cfg.get("depends_on") or []
            if isinstance(deps, dict):
                deps = list(deps.keys())
            for dep in deps:
                if dep in svc_id_map:
                    tgt_id = svc_id_map[dep]
                    edges.append(
                        Edge(
                            id=f"{src_id}--{EdgeType.CONNECTS_TO.value}-->{tgt_id}",
                            source=src_id,
                            target=tgt_id,
                            type=EdgeType.CONNECTS_TO,
                            plane=Plane.DEPLOY,
                            provenance=prov,
                        )
                    )

    def _parse_helm_chart(
        self,
        ws: Workspace,
        repo_name: str,
        repo_id: str,
        chart_file: Path,
        nodes: list[Node],
        edges: list[Edge],
    ) -> None:
        try:
            data = yaml.safe_load(chart_file.read_text(encoding="utf-8")) or {}
        except (yaml.YAMLError, OSError):
            return
        if not isinstance(data, dict) or "name" not in data:
            return
        rel = ws.rel_path(repo_name, chart_file)
        chart_name = str(data["name"])
        art_id = f"art:helm:{chart_name}"
        prov = Provenance(
            method=ExtractionMethod.DETERMINISTIC,
            extractor=self.name,
            evidence=[Evidence(repo=repo_name, file_path=rel)],
        )
        nodes.append(
            Node(
                id=art_id,
                type=NodeType.ARTIFACT,
                kind="helm_chart",
                plane=Plane.BUILD,
                name=chart_name,
                properties={
                    "version": data.get("version"),
                    "appVersion": data.get("appVersion"),
                    "repo": repo_name,
                },
                provenance=prov,
            )
        )
        edges.append(
            Edge(
                id=f"{repo_id}--{EdgeType.BUILDS.value}-->{art_id}",
                source=repo_id,
                target=art_id,
                type=EdgeType.BUILDS,
                plane=Plane.CROSS_PLANE,
                provenance=prov,
            )
        )

    def _parse_k8s_manifest(
        self,
        ws: Workspace,
        repo_name: str,
        repo_id: str,
        yml_path: Path,
        nodes: list[Node],
        edges: list[Edge],
    ) -> None:
        try:
            text = yml_path.read_text(encoding="utf-8", errors="ignore")
        except OSError:
            return
        # Skip Helm templates containing Go template syntax
        if "{{" in text:
            return
        try:
            docs = list(yaml.safe_load_all(text))
        except yaml.YAMLError:
            return

        rel = ws.rel_path(repo_name, yml_path)
        prov = Provenance(
            method=ExtractionMethod.DETERMINISTIC,
            extractor=self.name,
            evidence=[Evidence(repo=repo_name, file_path=rel)],
        )

        for doc in docs:
            if not isinstance(doc, dict):
                continue
            kind = doc.get("kind")
            if kind not in {"Deployment", "StatefulSet", "DaemonSet"}:
                continue
            meta = doc.get("metadata") or {}
            name = meta.get("name")
            if not name:
                continue

            svc_id = f"svc:k8s:{name}"
            nodes.append(
                Node(
                    id=svc_id,
                    type=NodeType.RUNTIME_SERVICE,
                    kind=f"k8s_{kind.lower()}",
                    plane=Plane.DEPLOY,
                    name=str(name),
                    properties={"repo": repo_name, "manifest": rel},
                    provenance=prov,
                )
            )
            edges.append(
                Edge(
                    id=f"{repo_id}--{EdgeType.CONTAINS.value}-->{svc_id}",
                    source=repo_id,
                    target=svc_id,
                    type=EdgeType.CONTAINS,
                    plane=Plane.CROSS_PLANE,
                    provenance=prov,
                )
            )

            containers = (
                doc.get("spec", {})
                .get("template", {})
                .get("spec", {})
                .get("containers", [])
            )
            if isinstance(containers, list):
                for c in containers:
                    if not isinstance(c, dict):
                        continue
                    img = c.get("image")
                    if img:
                        art_id = _normalize_image_id(str(img))
                        nodes.append(
                            Node(
                                id=art_id,
                                type=NodeType.ARTIFACT,
                                kind="docker_image",
                                plane=Plane.BUILD,
                                name=str(img).split(":")[0],
                                properties={"image_ref": str(img)},
                                provenance=prov,
                            )
                        )
                        edges.append(
                            Edge(
                                id=f"{svc_id}--{EdgeType.RUNS.value}-->{art_id}",
                                source=svc_id,
                                target=art_id,
                                type=EdgeType.RUNS,
                                plane=Plane.CROSS_PLANE,
                                provenance=prov,
                            )
                        )
