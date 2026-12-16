import json
from collections import Counter
from pathlib import Path

from jinja2 import Environment, FileSystemLoader

from codekg.models.schema import KnowledgeGraph


def render_html_report(kg: KnowledgeGraph, out_path: Path) -> Path:
    """Render a self-contained interactive HTML report using Cytoscape.js."""
    template_dir = Path(__file__).parent
    env = Environment(loader=FileSystemLoader(str(template_dir)), autoescape=True)
    template = env.get_template("template.html")

    plane_counts = dict(Counter(n.plane.value for n in kg.nodes))
    type_counts = dict(Counter(n.type.value for n in kg.nodes))
    method_counts = dict(Counter(n.provenance.method.value for n in kg.nodes))

    cy_elements = []
    for n in kg.nodes:
        cy_elements.append(
            {
                "data": {
                    "id": n.id,
                    "label": n.name,
                    "type": n.type.value,
                    "kind": n.kind or "",
                    "plane": n.plane.value,
                    "summary": n.summary or "",
                    "method": n.provenance.method.value,
                    "extractor": n.provenance.extractor,
                    "evidence": [e.model_dump() for e in n.provenance.evidence],
                    "properties": n.properties,
                }
            }
        )
    for e in kg.edges:
        cy_elements.append(
            {
                "data": {
                    "id": e.id,
                    "source": e.source,
                    "target": e.target,
                    "label": e.type.value,
                    "plane": e.plane.value,
                    "description": e.description or "",
                    "method": e.provenance.method.value,
                }
            }
        )

    html = template.render(
        schema_version=kg.schema_version,
        repos=kg.repos,
        node_count=len(kg.nodes),
        edge_count=len(kg.edges),
        plane_counts=plane_counts,
        type_counts=type_counts,
        method_counts=method_counts,
        run_metrics=kg.run_metrics,
        elements_json=json.dumps(cy_elements),
    )
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(html, encoding="utf-8")
    return out_path
