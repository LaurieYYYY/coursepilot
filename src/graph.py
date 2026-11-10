"""Project the prerequisite branch of an eligibility proof into a graph."""

from .constraints import check_eligibility, target_academic_year
from .models import (
    EligibilityReport,
    GraphEdge,
    GraphNode,
    GraphNodeStatus,
    GraphView,
    StudentProfile,
)
from .repository import open_repository


def get_prerequisite_graph(subject_id: str, profile: StudentProfile) -> GraphView:
    graph, _ = explain_prerequisites(subject_id, profile)
    return graph


def explain_prerequisites(
    subject_id: str, profile: StudentProfile,
) -> tuple[GraphView, EligibilityReport]:
    """Return the graph and its original report from a single rule evaluation."""
    report = check_eligibility(subject_id, profile)
    year = target_academic_year(profile)
    with open_repository() as repository:
        labels = repository.subject_labels(year)

    trace = {step.rule_or_node_id: step for step in report.proof_trace}
    eligibility = report.proof_trace[-1]
    root = next(
        (trace[node_id] for node_id in eligibility.inputs
         if trace[node_id].operation == "prerequisite"),
        eligibility,
    )

    nodes: list[GraphNode] = []
    edges: list[GraphEdge] = []
    statuses: dict[str, GraphNodeStatus] = {}
    operators = {}
    pending = [root]
    while pending:
        step = pending.pop()
        node_id = step.rule_or_node_id
        node_subject = None
        status: GraphNodeStatus = step.result
        if step is root:
            node_subject = report.subject_id
            label = labels.get(node_subject, node_subject)
        elif step.operation == "course":
            node_subject, = step.evidence_subject_ids
            label = labels.get(node_subject, node_subject)
            if status == "satisfied":
                status = "completed"
        elif step.operation == "unverified_condition":
            label = step.condition_text or "Unverified condition"
        else:
            operator = "any" if step.operation == "any" else "all"
            operators[node_id] = operator
            label = "OR" if operator == "any" else "AND"
            if not step.inputs:
                label += " (no conditions)"

        nodes.append(GraphNode(
            id=node_id, label=label, subject_id=node_subject, source_ids=step.source_ids,
        ))
        statuses[node_id] = status
        edges.extend(GraphEdge(source=node_id, target=child) for child in step.inputs)
        pending.extend(trace[child] for child in reversed(step.inputs))

    graph = GraphView(
        nodes=nodes, edges=edges, node_statuses=statuses, operator_nodes=operators,
        legend={
            "completed": "Completed subject",
            "satisfied": "Satisfied condition",
            "missing": "Unmet condition or alternative",
            "unknown": "Missing or unverified information",
        },
        academic_year=year, source_ids=report.source_ids,
    )
    return graph, report
