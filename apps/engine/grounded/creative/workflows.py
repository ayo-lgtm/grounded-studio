"""Visual Workflow Automation DAG Engine (18 node types, versioning, node-level retry)."""
from __future__ import annotations

import copy
import time
import uuid
from dataclasses import dataclass, field, asdict
from typing import Any, Callable


NODE_TYPES: tuple[str, ...] = (
    "user_input",
    "document",
    "research",
    "script_generation",
    "storyboard",
    "character_creation",
    "image_generation",
    "video_generation",
    "motion_transfer",
    "voice_generation",
    "audio_processing",
    "subtitle_generation",
    "quality_evaluation",
    "conditional_branch",
    "human_review",
    "render",
    "export",
    "authorized_publish",
)


@dataclass
class WorkflowNode:
    node_id: str
    node_type: str
    label: str
    config: dict[str, Any] = field(default_factory=dict)
    x: int = 0
    y: int = 0
    status: str = "pending"
    output: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass
class WorkflowEdge:
    source: str
    target: str
    condition: str | None = None

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


class VisualWorkflow:
    def __init__(self, name: str, *, budget_usd: float = 2.0):
        self.workflow_id = f"wf_{uuid.uuid4().hex[:10]}"
        self.name = name
        self.version = 1
        self.budget_usd = budget_usd
        self.nodes: dict[str, WorkflowNode] = {}
        self.edges: list[WorkflowEdge] = []
        self.history: list[dict[str, Any]] = []

    def add_node(self, node_type: str, label: str, *, node_id: str | None = None, config: dict[str, Any] | None = None, x: int = 0, y: int = 0) -> WorkflowNode:
        if node_type not in NODE_TYPES:
            raise ValueError(f"Unsupported node type: {node_type}")
        nid = node_id or f"n_{uuid.uuid4().hex[:6]}"
        node = WorkflowNode(node_id=nid, node_type=node_type, label=label, config=config or {}, x=x, y=y)
        self.nodes[nid] = node
        return node

    def connect(self, source: str, target: str, condition: str | None = None) -> None:
        if source not in self.nodes or target not in self.nodes:
            raise KeyError("Edge endpoints must exist in workflow")
        self.edges.append(WorkflowEdge(source=source, target=target, condition=condition))

    def duplicate(self, new_name: str) -> "VisualWorkflow":
        cloned = VisualWorkflow(new_name, budget_usd=self.budget_usd)
        cloned.nodes = {k: WorkflowNode(**copy.deepcopy(v.to_dict())) for k, v in self.nodes.items()}
        cloned.edges = [WorkflowEdge(**copy.deepcopy(e.to_dict())) for e in self.edges]
        for n in cloned.nodes.values():
            n.status = "pending"
            n.output = {}
        return cloned

    def topological_order(self) -> list[str]:
        indeg: dict[str, int] = {nid: 0 for nid in self.nodes}
        adj: dict[str, list[str]] = {nid: [] for nid in self.nodes}
        for e in self.edges:
            adj[e.source].append(e.target)
            indeg[e.target] += 1
        queue = [nid for nid, d in indeg.items() if d == 0]
        order: list[str] = []
        while queue:
            cur = queue.pop(0)
            order.append(cur)
            for nxt in adj[cur]:
                indeg[nxt] -= 1
                if indeg[nxt] == 0:
                    queue.append(nxt)
        if len(order) != len(self.nodes):
            raise ValueError("Workflow graph contains a cycle")
        return order

    def execute(self, handlers: dict[str, Callable[[WorkflowNode, dict[str, Any]], dict[str, Any]]] | None = None) -> dict[str, Any]:
        order = self.topological_order()
        started = time.time()
        hmap = handlers or {}
        context: dict[str, Any] = {}
        for nid in order:
            node = self.nodes[nid]
            if node.status == "completed" and node.output:
                context[nid] = node.output
                continue
            fn = hmap.get(node.node_type)
            try:
                node.output = fn(node, context) if fn else {"node_type": node.node_type, "label": node.label, "ok": True}
                node.status = "completed"
                context[nid] = node.output
            except Exception as exc:
                node.status = "failed"
                node.output = {"error": type(exc).__name__}
                break
        record = {
            "executed_at": started,
            "duration_ms": round((time.time() - started) * 1000, 2),
            "completed_nodes": [n.node_id for n in self.nodes.values() if n.status == "completed"],
            "failed_nodes": [n.node_id for n in self.nodes.values() if n.status == "failed"],
        }
        self.history.append(record)
        return record

    def to_dict(self) -> dict[str, Any]:
        return {
            "workflow_id": self.workflow_id,
            "name": self.name,
            "version": self.version,
            "budget_usd": self.budget_usd,
            "nodes": [n.to_dict() for n in self.nodes.values()],
            "edges": [e.to_dict() for e in self.edges],
            "history": self.history,
        }


def default_production_template() -> VisualWorkflow:
    wf = VisualWorkflow("Anime / Creative Short End-to-End", budget_usd=2.0)
    chain = [
        ("user_input", "Creative Brief"),
        ("script_generation", "Script"),
        ("storyboard", "Storyboard"),
        ("character_creation", "Characters"),
        ("video_generation", "Scene Generation"),
        ("voice_generation", "Narration"),
        ("quality_evaluation", "Motion & QA Gate"),
        ("subtitle_generation", "Captions"),
        ("render", "Final Render"),
        ("export", "Export MP4"),
    ]
    prev = None
    for idx, (nt, lbl) in enumerate(chain):
        n = wf.add_node(nt, lbl, x=idx * 170, y=100)
        if prev:
            wf.connect(prev.node_id, n.node_id)
        prev = n
    return wf
