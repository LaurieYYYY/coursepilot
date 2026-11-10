"""Streamlit entry point for the StudyMate prerequisite explorer."""

import json
import sqlite3
from collections import Counter
from textwrap import fill

import streamlit as st

from src.constraints import target_academic_year
from src.graph import explain_prerequisites
from src.models import AssessmentPreferences, EligibilityReport, GraphView, StudentProfile
from src.repository import open_repository


COLORS = {
    "completed": "#bfdbfe",
    "satisfied": "#bbf7d0",
    "missing": "#fecaca",
    "unknown": "#e5e7eb",
}
RESTRICTIONS = {
    "prerequisite": "Pre-requisite",
    "exclusion": "Exclusion",
    "corequisite": "Co-requisite",
}
REASONS = {
    "subject_unknown": "The subject is missing from the catalogue.",
    "subject_version_missing": "The subject has no record for the target academic year.",
    "subject_rule_missing": "There is no rule record for the target academic year.",
    "subject_rule_unverified": "The rule record has not been verified.",
    "prerequisite_unrecorded": "Pre-requisite information has not been verified.",
    "exclusion_unrecorded": "Exclusion information has not been verified.",
    "corequisite_unrecorded": "Co-requisite information has not been verified.",
    "prerequisite_missing": "At least one required pre-requisite condition is unmet.",
    "prerequisite_condition_unverified": "An unverified condition may affect the pre-requisite result.",
    "exclusion_conflict": "A completed or planned subject conflicts with this target.",
    "corequisite_conditions_unsupported": "The recorded Co-requisite cannot be verified from this profile.",
}


def update_completed_subjects() -> None:
    profile = st.session_state.profile
    st.session_state.profile = profile.model_copy(update={
        "completed_subject_ids": st.session_state.completed_subject_input,
    })


def render_graph(graph: GraphView) -> None:
    def quote(value: str) -> str:
        return json.dumps(value, ensure_ascii=False)

    lines = [
        "digraph {",
        "rankdir=LR;",
        'node [shape=box, style=filled, color="#475569", fontcolor="#0f172a"];',
    ]
    for node in graph.nodes:
        status = graph.node_statuses[node.id]
        label = f"{fill(node.label, width=32)}\n{status.capitalize()}"
        lines.append(
            f"{quote(node.id)} [label={quote(label)}, fillcolor={quote(COLORS[status])}];"
        )
    for edge in graph.edges:
        lines.append(f"{quote(edge.source)} -> {quote(edge.target)};")
    lines.append("}")
    st.graphviz_chart("\n".join(lines), width="stretch")
    st.caption(" · ".join(f"{key.capitalize()} — {label}" for key, label in graph.legend.items()))


def render_summary(report: EligibilityReport, labels: dict[str, str]) -> None:
    st.subheader("Eligibility")
    st.write(f"**Overall eligibility** · {report.status.value.capitalize()}")
    steps = {step.operation: step for step in report.proof_trace if step.operation in RESTRICTIONS}
    result_labels = {"satisfied": "Satisfied", "missing": "Unmet", "unknown": "Unknown"}
    for kind, column in zip(RESTRICTIONS, st.columns(len(RESTRICTIONS))):
        step = steps.get(kind)
        result = result_labels[step.result] if step else "Unknown"
        column.write(f"**{RESTRICTIONS[kind]}** · {result}")

    for code in report.reason_codes:
        if code in REASONS:
            st.caption(REASONS[code])
    for heading, subjects in (
        ("Missing required subjects", report.missing_prerequisites),
        ("Conflicting subjects", report.conflicts),
    ):
        if subjects:
            st.write(f"**{heading}**")
            for subject_id in subjects:
                st.text(labels.get(subject_id, subject_id))


def main() -> None:
    st.set_page_config(page_title="StudyMate · Prerequisite Explorer", layout="wide")
    st.title("StudyMate Prerequisite Explorer")
    if "profile" not in st.session_state:
        st.session_state.profile = StudentProfile(
            programme_id="AMA_APPLIED_MATH",
            intake_year="2025/26",
            target_term="2026/27-S2",
            completed_subject_ids=[],
            selected_subject_ids=[],
            max_credits=15,
            interests=[],
            assessment_preferences=AssessmentPreferences(
                prefer_project_based=False, avoid_final_exam=False,
            ),
        )

    profile = st.session_state.profile
    year = target_academic_year(profile)
    try:
        with open_repository() as repository:
            labels = repository.subject_labels(year)
            targets = [version.subject_id for version in repository.versions(year)]
    except sqlite3.Error:
        st.error("Could not read the StudyMate database. Follow the README to build or select one.")
        return

    if not targets:
        st.info(f"No target subjects have a version for {year}.")
        return

    for subject_id in profile.completed_subject_ids:
        labels.setdefault(subject_id, subject_id)
    counts = Counter(labels.values())
    option_labels = {
        subject_id: f"{label} [{subject_id}]" if counts[label] > 1 else label
        for subject_id, label in labels.items()
    }
    st.sidebar.header("Student profile")
    st.sidebar.caption(f"{profile.programme_id} · Intake {profile.intake_year} · {profile.target_term}")
    st.session_state.completed_subject_input = profile.completed_subject_ids
    st.sidebar.multiselect(
        "Completed subjects", sorted(labels, key=option_labels.get), format_func=option_labels.get,
        key="completed_subject_input", on_change=update_completed_subjects,
    )
    target = st.selectbox(
        "Target subject", sorted(targets, key=option_labels.get), format_func=option_labels.get,
        key="target_subject_id",
    )
    graph, report = explain_prerequisites(target, st.session_state.profile)

    render_summary(report, labels)
    st.subheader(f"Pre-requisite graph · {graph.academic_year}")
    render_graph(graph)

    st.subheader("Sources")
    if not graph.source_ids:
        st.caption("No source is available for this result.")
    with open_repository() as repository:
        for source_id in graph.source_ids:
            source = repository.get_source_ref(source_id)
            st.write(f"**{source.document_title}** · {source.page_or_section}")
            st.caption(f"{source.academic_year} · {source.source_id}")
            if source.url_or_document.startswith(("https://", "http://")):
                st.link_button("Open source", source.url_or_document)
            else:
                st.text(source.url_or_document)


if __name__ == "__main__":
    main()
