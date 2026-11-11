"""Streamlit entry point for the StudyMate explorer, planner, and Chatbot."""

import json
import os
import sqlite3
from collections import Counter
from dataclasses import dataclass
from pathlib import Path
from textwrap import fill

import streamlit as st

from scripts.import_sqlite import build_database, public_inputs
from src.chat import run_chat
from src.constraints import ELIGIBILITY_REASON_TEXT, target_academic_year
from src.graph import explain_prerequisites
from src.models import (
    AssessmentPreferences, ChatMessage, EligibilityReport, EligibilityStatus, GraphView,
    PlanReport, ProfileChange, Recommendation, SetCreditCap, SimulationResult,
    StudentProfile, SubjectListChange,
)
from src.planner import simulate_profile_change, validate_plan
from src.recommender import normalize_interest, recommendation_lists
from src.repository import DEFAULT_DB_PATH, open_repository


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


@dataclass
class Preview:
    base_profile: StudentProfile
    change: ProfileChange
    target: str | None
    result: SimulationResult
    refreshed: bool = False


def update_completed_subjects() -> None:
    profile = st.session_state.profile
    st.session_state.profile = profile.model_copy(update={
        "completed_subject_ids": st.session_state.completed_subject_input,
    })


def update_preferences() -> None:
    state = st.session_state
    state.profile = state.profile.model_copy(update={
        "interests": state.interest_input,
        "assessment_preferences": AssessmentPreferences(
            prefer_project_based=state.project_input,
            avoid_final_exam=state.exam_input,
        ),
        "max_credits": state.credit_cap_input,
    })


def edit_plan(subject_id: str, add: bool) -> None:
    profile = st.session_state.profile
    selected = profile.selected_subject_ids
    if add:
        selected = list(dict.fromkeys([*selected, subject_id]))
    else:
        selected = [item for item in selected if item != subject_id]
    st.session_state.profile = profile.model_copy(update={"selected_subject_ids": selected})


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

    render_eligibility_details(report, labels)


def render_eligibility_details(report: EligibilityReport, labels: dict[str, str]) -> None:
    if report.status != EligibilityStatus.ELIGIBLE:
        for code in report.reason_codes:
            st.caption(ELIGIBILITY_REASON_TEXT[code])
    for heading, subjects in (
        ("Missing required subjects", report.missing_prerequisites),
        ("Conflicting subjects", report.conflicts),
    ):
        if subjects:
            st.write(f"**{heading}**")
            for subject_id in subjects:
                st.text(labels.get(subject_id, subject_id))


def render_sources(source_ids: list[str]) -> None:
    if not source_ids:
        st.caption("No source is available for this result.")
        return
    with open_repository() as repository:
        for source_id in source_ids:
            source = repository.get_source_ref(source_id)
            st.write(f"**{source.document_title}** · {source.page_or_section}")
            st.caption(f"{source.academic_year} · {source.source_id}")
            if source.url_or_document.startswith(("https://", "http://")):
                st.link_button("Open source", source.url_or_document)
            else:
                st.text(source.url_or_document)


def render_plan(plan: PlanReport, labels: dict[str, str], *, editable: bool = False) -> None:
    total = "Unknown" if plan.total_credits is None else f"{plan.total_credits:g}"
    st.metric("Total credits", total)
    st.write(f"**Plan status** · {plan.status.capitalize()} · Credit cap {plan.credit_cap:g}")
    for violation in plan.violations:
        st.error(violation)
    for warning in plan.warnings:
        st.warning(warning)
    if not plan.per_subject_reports:
        st.caption("Your plan is empty.")
    for report in plan.per_subject_reports:
        subject_id = report.subject_id
        label = labels.get(subject_id, subject_id)
        st.write(f"**{label}** · Eligibility {report.status.value}")
        render_eligibility_details(report, labels)
        if report.source_ids:
            st.caption(f"Sources · {', '.join(report.source_ids)}")
        if editable:
            st.button(
                f"Remove {label}", key=f"remove_{subject_id}",
                on_click=edit_plan, args=(subject_id, False),
            )


def render_planner(profile: StudentProfile, labels: dict[str, str]) -> None:
    ranked, pending = recommendation_lists(profile)
    plan = validate_plan(profile)

    st.header(f"Semester Planner · {profile.target_term}")
    recommendations, selected = st.columns(2)
    with recommendations:
        st.subheader("Recommended subjects")
        if not ranked:
            st.info("No individually eligible subjects have a verified listing for this term.")
        for rank, item in enumerate(ranked, start=1):
            st.write(f"**{rank}. {labels.get(item.subject_id, item.code)}** · Score {item.score:.3f}")
            for reason in item.reasons:
                st.caption(reason)
            in_plan = item.subject_id in profile.selected_subject_ids
            st.button(
                "In plan" if in_plan else f"Add {item.code}", key=f"add_{item.subject_id}",
                disabled=in_plan, on_click=edit_plan, args=(item.subject_id, True),
            )
        if pending:
            with st.expander("Subjects to verify"):
                for item in pending:
                    st.write(f"**{labels.get(item.subject_id, item.code)}**")
                    st.caption(
                        f"Eligibility {item.eligibility.value} · Offering {item.offering_status.value}"
                    )
                    for reason in item.reasons:
                        st.caption(reason)

    with selected:
        st.subheader("Selected plan")
        render_plan(plan, labels, editable=True)

    sources = list(dict.fromkeys(
        source_id for item in [*ranked, *pending, plan]
        for source_id in item.source_ids
    ))
    if sources:
        with st.expander("Planner sources"):
            render_sources(sources)


def save_preview(change: ProfileChange, target: str | None, *, refreshed: bool = False) -> None:
    state = st.session_state
    base = state.profile.model_copy(deep=True)
    result = simulate_profile_change(base, change, graph_subject_id=target)
    state.what_if_preview = Preview(base, change, target, result, refreshed)


def cancel_preview() -> None:
    st.session_state.pop("what_if_preview", None)


def apply_preview() -> None:
    state = st.session_state
    preview = state.what_if_preview
    target = state.get("target_subject_id")
    if state.profile != preview.base_profile or target != preview.target:
        save_preview(preview.change, target, refreshed=True)
        return
    state.profile = preview.result.updated_profile
    cancel_preview()


def render_what_if(profile: StudentProfile, labels: dict[str, str], target: str | None) -> None:
    st.header("What-if")
    action = st.selectbox("Change to preview", ["Remove a completed subject", "Adjust the credit cap"])
    change = None
    if action == "Remove a completed subject":
        if profile.completed_subject_ids:
            subject_id = st.selectbox(
                "Completed subject to remove", sorted(set(profile.completed_subject_ids), key=labels.get),
                format_func=labels.get, key="what_if_subject",
            )
            change = ProfileChange(SubjectListChange(type="remove_completed_subject", subject_id=subject_id))
        else:
            st.caption("Add a completed subject in the sidebar to preview removing it.")
    else:
        cap = st.number_input(
            "Proposed credit cap", min_value=0.0, value=profile.max_credits, step=0.5,
            key="what_if_credit_cap",
        )
        change = ProfileChange(SetCreditCap(type="set_credit_cap", max_credits=cap))

    if st.button("Preview", disabled=change is None) and change is not None:
        save_preview(change, target)

    preview = st.session_state.get("what_if_preview")
    if preview is None:
        return

    payload = preview.change.root
    if isinstance(payload, SubjectListChange):
        label = labels.get(payload.subject_id, payload.subject_id)
        st.subheader(f"Preview · Remove {label} from completed subjects")
    elif isinstance(payload, SetCreditCap):
        st.subheader(f"Preview · Credit cap {preview.base_profile.max_credits:g} → {payload.max_credits:g}")

    if profile != preview.base_profile or target != preview.target:
        st.warning("The profile or target subject changed. Apply will refresh this preview for review.")
    elif preview.refreshed:
        st.info("Preview refreshed. Review the updated results and click Apply to confirm.")

    result = preview.result
    st.write("**Eligibility changes**")
    if result.eligibility_deltas:
        st.table([
            {
                "Subject": labels.get(item.subject_id, item.subject_id),
                "Before": item.before.value if item.before else "—",
                "After": item.after.value if item.after else "—",
            }
            for item in result.eligibility_deltas
        ])
    else:
        st.caption("No eligibility status changes.")

    st.write("**Changes to ranked recommendations**")
    if result.recommendation_deltas:
        def rank_label(rank: int | None, item: Recommendation | None) -> str:
            return f"#{rank} · Score {item.score:.3f}" if item else "Outside ranked list"

        st.table([
            {
                "Subject": labels.get(item.subject_id, item.subject_id),
                "Before": rank_label(item.before_rank, item.before),
                "After": rank_label(item.after_rank, item.after),
            }
            for item in result.recommendation_deltas
        ])
    else:
        st.caption("No changes to ranked recommendations.")

    for delta in result.graph_deltas or []:
        label = labels.get(delta.subject_id, delta.subject_id)
        with st.expander(f"Pre-requisite graph preview · {label}", expanded=delta.before != delta.after):
            for heading, graph, column in zip(("Before", "After"), (delta.before, delta.after), st.columns(2)):
                if graph:
                    with column:
                        st.write(f"**{heading}**")
                        render_graph(graph)

    st.write("**Plan after change**")
    render_plan(result.plan_report, labels)
    apply, cancel = st.columns(2)
    apply.button("Apply", on_click=apply_preview)
    cancel.button("Cancel", on_click=cancel_preview)


def render_chat(profile: StudentProfile) -> None:
    st.header("Chatbot")
    st.caption("Ask in English about a subject, your eligibility, or what to take next.")
    turns = st.session_state.setdefault("chat_turns", [])
    if question := st.chat_input("Ask StudyMate", key="chat_question"):
        history = [ChatMessage(role="user", content=message) for message, _ in turns]
        turns.append((question, run_chat(question, profile, history)))

    for question, response in turns:
        with st.chat_message("user"):
            st.text(question)
        with st.chat_message("assistant"):
            st.markdown(response.answer)
            if response.source_ids:
                with st.expander("Answer sources"):
                    render_sources(response.source_ids)


@st.cache_resource(show_spinner=False)
def prepare_public_database(output: Path) -> None:
    """Build the bundled data once per server process, before serving a session."""
    build_database(public_inputs(), output)


def main() -> None:
    st.set_page_config(page_title="StudyMate · Prerequisite Explorer", layout="wide")
    st.title("StudyMate Prerequisite Explorer")
    if not os.environ.get("STUDYMATE_DB_PATH"):
        try:
            prepare_public_database(DEFAULT_DB_PATH)
        except (OSError, ValueError, sqlite3.Error) as error:
            st.error(f"Could not build the StudyMate database from data/public/. {error}")
            return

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
            topic_tags = repository.topic_tags(year)
    except sqlite3.Error:
        st.error("Could not read the StudyMate database. Follow the README to build or select one.")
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
    interests = sorted({normalize_interest(tag) for tag in profile.interests} - {""})
    st.session_state.interest_input = interests
    st.session_state.project_input = profile.assessment_preferences.prefer_project_based
    st.session_state.exam_input = profile.assessment_preferences.avoid_final_exam
    st.session_state.credit_cap_input = profile.max_credits
    st.sidebar.multiselect(
        "Interests", sorted(set(topic_tags) | set(interests)),
        key="interest_input", on_change=update_preferences,
    )
    st.sidebar.checkbox("Prefer project-based assessment", key="project_input", on_change=update_preferences)
    st.sidebar.checkbox("Avoid final exam", key="exam_input", on_change=update_preferences)
    st.sidebar.number_input(
        "Maximum credits", min_value=0.0, step=0.5, key="credit_cap_input", on_change=update_preferences,
    )

    target = None
    if targets:
        target = st.selectbox(
            "Target subject", sorted(targets, key=option_labels.get), format_func=option_labels.get,
            key="target_subject_id",
        )
        graph, report = explain_prerequisites(target, profile)
        render_summary(report, labels)
        st.subheader(f"Pre-requisite graph · {graph.academic_year}")
        render_graph(graph)
        st.subheader("Sources")
        render_sources(graph.source_ids)
    else:
        st.info(f"No target subjects have a version for {year}.")

    render_planner(profile, labels)
    render_what_if(profile, labels, target)
    render_chat(profile)


if __name__ == "__main__":
    main()
