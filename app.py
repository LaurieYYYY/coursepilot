"""Streamlit entry point for CoursePilot."""

import json
import os
import sqlite3
from collections import Counter
from pathlib import Path
from textwrap import fill

import streamlit as st

from scripts.import_sqlite import build_database, public_inputs
from src.chat import run_chat
from src.constraints import ELIGIBILITY_REASON_TEXT, target_academic_term, target_academic_year
from src.graph import explain_prerequisites
from src.models import (
    AssessmentPreferences, ChatMessage, ChatResponse, ConversationState, EligibilityReport, EligibilityStatus, GraphView,
    PREFERENCE_FIELDS, PlanReport, ProfileChange, ProfilePreview, Recommendation, SetCreditCap,
    StudentProfile, SubjectListChange, SubjectVersion, UpdatePreferences,
)
from src.planner import apply_profile_preview, preview_profile_change, validate_plan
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
SEMESTERS = {"S1": "Semester 1", "S2": "Semester 2", "S3": "Summer Term"}
PROGRAMME_NAMES = {"AMA_APPLIED_MATH": "Applied Mathematics"}
GRAPH_TAB = "Prerequisite Graph"
PLANNER_TAB = "Semester Planner"

PAGE_STYLES = """
<style>
    [data-testid="stMainBlockContainer"] {
        max-width: 72rem;
        padding-top: 3.5rem;
        padding-bottom: 2rem;
    }
    .st-key-coursepilot-brand {
        padding: 1.1rem 1.4rem 1.25rem;
        border-radius: 1rem;
        background: linear-gradient(115deg, #172554, #1e3a8a);
    }
    .st-key-coursepilot-brand h1 {
        color: #fff;
        font-size: clamp(1.85rem, 4vw, 2.6rem);
        letter-spacing: -.045em;
        padding: 0;
    }
    .st-key-coursepilot-brand p {
        color: #e0e7ff;
        margin-bottom: 0;
    }
    [data-testid="stTabs"] [role="tablist"] {
        overflow-x: auto;
    }
    [data-testid="stTabs"] [role="tab"] {
        flex-shrink: 0;
        min-height: 2.75rem;
    }
    [data-testid="stTabs"] [role="tabpanel"] {
        padding-top: .3rem;
    }
</style>
"""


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
        'graph [nodesep=0.32, ranksep=0.48];',
        'node [shape=box, style="rounded,filled", color="#475569", fontcolor="#0f172a", fontname="Helvetica"];',
        'edge [color="#64748b"];',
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
    with st.container(border=True):
        st.write(f"**Overall eligibility** · {report.status.value.capitalize()}")
        steps = {step.operation: step for step in report.proof_trace if step.operation in RESTRICTIONS}
        result_labels = {"satisfied": "Satisfied", "missing": "Unmet", "unknown": "Unknown"}
        outcomes = [
            f"{label} · {result_labels[steps[kind].result] if kind in steps else 'Unknown'}"
            for kind, label in RESTRICTIONS.items()
        ]
        st.caption("  |  ".join(outcomes))
        if report.status != EligibilityStatus.ELIGIBLE:
            with st.expander("Eligibility details"):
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
            st.caption(f"{heading} · " + " | ".join(labels.get(subject_id, subject_id) for subject_id in subjects))


def render_sources(source_ids: list[str]) -> None:
    if not source_ids:
        st.caption("No source is available for this result.")
        return
    with open_repository() as repository:
        for source_id in source_ids:
            source = repository.get_source_ref(source_id)
            with st.container(horizontal=True, horizontal_alignment="right", vertical_alignment="center"):
                with st.container(width="stretch"):
                    st.write(f"**{source.document_title}** · {source.page_or_section}")
                    st.caption(f"{source.academic_year} · {source.source_id}")
                    if not source.url_or_document.startswith(("https://", "http://")):
                        st.text(source.url_or_document)
                if source.url_or_document.startswith(("https://", "http://")):
                    st.link_button("Open source", source.url_or_document)


def render_plan(plan: PlanReport, labels: dict[str, str], *, editable: bool = False) -> None:
    total = "Unknown" if plan.total_credits is None else f"{plan.total_credits:g}"
    with st.container(horizontal=True, vertical_alignment="center"):
        st.metric("Total credits", total, width="content")
        st.write(f"**{plan.status.capitalize()}** · Credit cap {plan.credit_cap:g}")
    for violation in plan.violations:
        st.error(violation)
    for warning in plan.warnings:
        st.warning(warning)
    if not plan.per_subject_reports:
        st.caption("Add a recommended subject to start your plan.")
    for report in plan.per_subject_reports:
        subject_id = report.subject_id
        label = labels.get(subject_id, subject_id)
        st.write(f"**{label}** · Eligibility {report.status.value}")
        if report.status != EligibilityStatus.ELIGIBLE:
            with st.expander(f"Eligibility details · {label}"):
                render_eligibility_details(report, labels)
        if editable:
            st.button(
                f"Remove {label}", key=f"remove_{subject_id}",
                on_click=edit_plan, args=(subject_id, False),
            )


def render_planner(profile: StudentProfile, labels: dict[str, str], term_label: str) -> None:
    ranked, pending = recommendation_lists(profile)
    plan = validate_plan(profile)

    st.subheader("Interactive Semester Planner")
    st.caption(term_label)
    recommendations, selected = st.columns((3, 2), gap="medium")
    with recommendations:
        st.markdown("**Recommended subjects**")
        if not ranked:
            st.info("No eligible subjects with a verified listing for this term.")
        for rank, item in enumerate(ranked, start=1):
            with st.container(border=True):
                st.write(f"**{rank}. {labels.get(item.subject_id, item.code)}**")
                in_plan = item.subject_id in profile.selected_subject_ids
                st.button(
                    "In plan" if in_plan else f"Add {item.code}", key=f"add_{item.subject_id}",
                    disabled=in_plan, on_click=edit_plan, args=(item.subject_id, True),
                )
                with st.expander(f"Why this subject? · Score {item.score:.3f}"):
                    for reason in item.reasons:
                        st.caption(reason)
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
        st.markdown("**Selected plan**")
        with st.container(border=True):
            render_plan(plan, labels, editable=True)

    sources = list(dict.fromkeys(
        source_id for item in [*ranked, *pending, plan]
        for source_id in item.source_ids
    ))
    if sources:
        with st.expander("Planner sources"):
            render_sources(sources)


def cancel_preview(preview_id: str | None = None) -> None:
    preview = st.session_state.get("what_if_preview")
    if preview and (preview_id is None or preview.preview_id == preview_id):
        st.session_state.pop("what_if_preview")


def apply_preview(preview_id: str) -> None:
    state = st.session_state
    preview = state.get("what_if_preview")
    if not preview or preview.preview_id != preview_id:
        return
    state.profile, refreshed = apply_profile_preview(
        state.profile, preview, graph_subject_id=state.get("target_subject_id"),
    )
    if refreshed is None:
        cancel_preview(preview_id)
        if isinstance(preview.change.root, UpdatePreferences):
            state.preferences_applied = True
    else:
        state.what_if_preview = refreshed


def open_planner() -> None:
    st.session_state.active_tab = PLANNER_TAB


def open_prerequisite_graph(subject_id: str) -> None:
    st.session_state.target_subject_id = subject_id
    st.session_state.active_tab = GRAPH_TAB


def create_preview(change: ProfileChange | None) -> None:
    if change is not None:
        state = st.session_state
        state.what_if_preview = preview_profile_change(
            state.profile, change, graph_subject_id=state.get("target_subject_id"),
        )


def render_what_if(profile: StudentProfile, labels: dict[str, str], target: str | None) -> None:
    st.subheader("Try a change")
    st.caption("Your profile updates only when you apply a preview.")
    action = st.radio(
        "Change to preview", ["Add a completed subject", "Adjust the credit cap"],
        horizontal=True, label_visibility="collapsed",
    )
    change = None
    if action == "Add a completed subject":
        options = sorted(labels.keys() - set(profile.completed_subject_ids), key=labels.get)
        if options:
            subject_id = st.selectbox(
                "Subject to mark completed", options, index=None,
                format_func=labels.get, key="what_if_subject",
            )
            if subject_id is not None:
                change = ProfileChange(SubjectListChange(type="add_completed_subject", subject_id=subject_id))
        else:
            st.caption("All available subjects are already marked as completed.")
    else:
        cap = st.number_input(
            "Proposed credit cap", min_value=0.0, value=profile.max_credits, step=0.5,
            key="what_if_credit_cap",
        )
        change = ProfileChange(SetCreditCap(type="set_credit_cap", max_credits=cap))

    st.button("Preview", type="primary", disabled=change is None, on_click=create_preview, args=(change,))

    render_pending_preview(profile, labels, target, location="what_if")


def render_pending_preview(
    profile: StudentProfile, labels: dict[str, str], target: str | None, *, location: str,
) -> None:
    preview = st.session_state.get("what_if_preview")
    if preview is None:
        return

    payload = preview.change.root
    if isinstance(payload, SubjectListChange):
        label = labels.get(payload.subject_id, payload.subject_id)
        if payload.type == "remove_completed_subject":
            st.subheader(f"Preview · Remove {label} from completed subjects")
        else:
            st.subheader(f"Preview · If you complete {label}")
    elif isinstance(payload, SetCreditCap):
        st.subheader(f"Preview · Credit cap {preview.base_profile.max_credits:g} → {payload.max_credits:g}")
    elif isinstance(payload, UpdatePreferences):
        st.subheader("Preview · Study preferences")
        before = preview.base_profile
        after = preview.result.updated_profile
        values = {
            "interests": (
                ", ".join(tag.replace("_", " ").capitalize() for tag in before.interests) or "None",
                ", ".join(tag.replace("_", " ").capitalize() for tag in after.interests) or "None",
            ),
            "prefer_project_based": (before.assessment_preferences.prefer_project_based, after.assessment_preferences.prefer_project_based),
            "avoid_final_exam": (before.assessment_preferences.avoid_final_exam, after.assessment_preferences.avoid_final_exam),
            "max_credits": (f"{before.max_credits:g}", f"{after.max_credits:g}"),
        }
        st.table([
            {"Setting": PREFERENCE_FIELDS[field], "Before": str(before_value), "After": str(after_value)}
            for field, (before_value, after_value) in values.items() if getattr(payload, field) is not None
        ])
        if preview.interests_without_tags:
            tags = ", ".join(preview.interests_without_tags)
            st.caption(f"No verified syllabus tags match {tags} in {target_academic_year(before)}.")

    if not preview.is_current(profile, target):
        st.warning("The profile or target subject changed. Apply will refresh this preview for review.")
    elif preview.refreshed:
        st.info("Preview refreshed. Review the updated results and click Apply to confirm.")

    result = preview.result
    if location == "chat":
        if not isinstance(payload, UpdatePreferences):
            st.caption(
                f"Eligibility changes · {len(result.eligibility_deltas)}  |  "
                f"Ranking changes · {len(result.recommendation_deltas)}  |  "
                f"Plan after change · {result.plan_report.status.capitalize()}"
            )
            st.caption("See the What-if tab for the full preview.")
        for violation in result.plan_report.violations:
            st.error(violation)
        for warning in result.plan_report.warnings:
            st.warning(warning)
    else:
        render_preview_impact(preview, labels)
    with st.container(horizontal=True):
        st.button(
            "Apply", type="primary", key=f"{location}_apply_{preview.preview_id}",
            on_click=apply_preview, args=(preview.preview_id,),
        )
        st.button(
            "Cancel", key=f"{location}_cancel_{preview.preview_id}",
            on_click=cancel_preview, args=(preview.preview_id,),
        )


def render_preview_impact(preview: ProfilePreview, labels: dict[str, str]) -> None:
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

    if preview.plan_before is not None:
        plan = preview.plan_before
        st.write(f"**Plan before change** · {plan.status.capitalize()} · Credit cap {plan.credit_cap:g}")
    st.write("**Plan after change**")
    render_plan(result.plan_report, labels)
    recommendation_sources = (
        source for delta in result.recommendation_deltas
        for item in (delta.before, delta.after)
        if item for source in item.source_ids
    )
    sources = list(dict.fromkeys([*result.plan_report.source_ids, *recommendation_sources]))
    if sources:
        with st.expander("Preview sources"):
            render_sources(sources)


def render_graph_shortcuts(
    response: ChatResponse, catalog: dict[str, SubjectVersion], year: str, turn: int,
) -> None:
    subjects = {}
    uses_unconfirmed_profile = False
    for action in response.action_results:
        if action.academic_year != year:
            continue
        for subject_id in action.subject_ids:
            if subject_id in catalog:
                subjects[subject_id] = catalog[subject_id].code
                uses_unconfirmed_profile |= action.profile_source in {"pending_preview", "hypothetical"}
    if not subjects:
        return

    with st.container(horizontal=True):
        for subject_id, code in subjects.items():
            label = "View prerequisite graph" if len(subjects) == 1 else f"View prerequisite graph for {code}"
            st.button(
                f"{label} →", type="tertiary", key=f"open_graph_{turn}_{subject_id}",
                on_click=open_prerequisite_graph, args=(subject_id,),
            )
    if uses_unconfirmed_profile:
        st.caption("The graph uses your confirmed profile.")


def render_chat(
    profile: StudentProfile, target: str | None, labels: dict[str, str], catalog: dict[str, SubjectVersion],
) -> None:
    state = st.session_state
    turns = state.setdefault("chat_turns", [])
    year, semester = target_academic_term(profile)
    count = len(catalog)
    noun = "subject" if count == 1 else "subjects"
    with st.expander(f"Browse {count} {noun} with {year} records"):
        if catalog:
            st.dataframe(
                {"Code": [item.code for item in catalog.values()], "Subject": [item.title for item in catalog.values()]},
                hide_index=True,
            )
        else:
            st.caption(f"No subject records for {year}.")

    starter = None
    welcome = st.empty()
    if not turns:
        with welcome.container(), st.container(border=True):
            st.subheader("What would you like to check?")
            st.caption(f"Your planning term is {SEMESTERS[semester]}, {year}.")
            with st.container(horizontal=True):
                next_term = "What can I take next?"
                if st.button(next_term, key="start_recommendation"):
                    starter = next_term
                if target in catalog:
                    eligibility = f"Can I take {catalog[target].code}?"
                    if st.button(eligibility, key="start_eligibility"):
                        starter = eligibility

    conversation = st.container()
    preview_panel = st.container()
    question = st.chat_input("Ask CoursePilot", key="chat_question") or starter
    if question:
        state.pop("preferences_applied", None)
        welcome.empty()
        with conversation, st.spinner("Checking your question…"):
            history = [ChatMessage(role="user", content=message) for message, _ in turns]
            response = run_chat(
                question, profile, history, conversation=state.get("conversation", ConversationState()),
                pending_preview=state.get("what_if_preview"), graph_subject_id=target,
            )
        if response.conversation is not None:
            state.conversation = response.conversation
        if response.clear_profile_preview:
            cancel_preview()
        elif response.profile_preview is not None:
            state.what_if_preview = response.profile_preview
        turns.append((question, response.model_copy(update={
            "conversation": None, "profile_preview": None, "clear_profile_preview": False,
            "action_plan": None,
            "action_results": [
                action.model_copy(update={"effective_profile": None, "tool_results": []})
                for action in response.action_results
                if action.status == "succeeded" and action.type in {"eligibility", "prerequisites"}
            ],
        })))

    with conversation:
        for turn, (question, response) in enumerate(turns):
            with st.chat_message("user"):
                st.text(question)
            with st.chat_message("CoursePilot", avatar=":material/explore:"):
                st.markdown(response.answer)
                render_graph_shortcuts(response, catalog, year, turn)
                if response.source_ids:
                    with st.expander("Answer sources"):
                        render_sources(response.source_ids)
    if state.get("what_if_preview") is not None:
        with preview_panel, st.container(border=True):
            render_pending_preview(profile, labels, target, location="chat")
    elif state.get("preferences_applied"):
        with preview_panel, st.container(horizontal=True, vertical_alignment="center"):
            st.markdown("**Preferences applied.**")
            st.button(
                "View updated recommendations →", type="tertiary", key="open_updated_planner",
                on_click=open_planner,
            )


@st.cache_resource(show_spinner=False)
def prepare_public_database(output: Path) -> None:
    """Build the bundled data once per server process, before serving a session."""
    build_database(public_inputs(), output)


def main() -> None:
    st.set_page_config(
        page_title="CoursePilot", page_icon=":material/explore:", layout="wide", initial_sidebar_state="auto",
    )
    st.html(PAGE_STYLES)
    with st.container(key="coursepilot-brand"):
        st.title("CoursePilot", anchor=False)
        st.caption("An AI Academic Planning Assistant for PolyU Students (Student Project)")
    if not os.environ.get("STUDYMATE_DB_PATH"):
        try:
            prepare_public_database(DEFAULT_DB_PATH)
        except (OSError, ValueError, sqlite3.Error) as error:
            st.error(f"Could not build the CoursePilot database from data/public/. {error}")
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
    year, semester = target_academic_term(profile)
    try:
        with open_repository() as repository:
            labels = repository.subject_labels(year)
            catalog = {version.subject_id: version for version in repository.versions(year)}
            topic_tags = repository.topic_tags(year)
    except sqlite3.Error:
        st.error("Could not read the CoursePilot database. Follow the README to build or select one.")
        return

    for subject_id in profile.completed_subject_ids:
        labels.setdefault(subject_id, subject_id)
    counts = Counter(labels.values())
    option_labels = {
        subject_id: f"{label} [{subject_id}]" if counts[label] > 1 else label
        for subject_id, label in labels.items()
    }
    st.sidebar.header("Your profile")
    programme = PROGRAMME_NAMES.get(profile.programme_id, profile.programme_id)
    st.sidebar.caption(f"{programme} · {profile.intake_year} intake")
    st.sidebar.write(f"**Planning term** · {SEMESTERS[semester]}, {year}")
    st.session_state.completed_subject_input = profile.completed_subject_ids
    st.sidebar.multiselect(
        "Completed subjects", sorted(labels, key=option_labels.get), format_func=option_labels.get,
        key="completed_subject_input", placeholder="Search by code or name", on_change=update_completed_subjects,
    )
    interests = sorted({normalize_interest(tag) for tag in profile.interests} - {""})
    st.session_state.interest_input = interests
    st.session_state.project_input = profile.assessment_preferences.prefer_project_based
    st.session_state.exam_input = profile.assessment_preferences.avoid_final_exam
    st.session_state.credit_cap_input = profile.max_credits
    with st.sidebar.expander("Planning preferences"):
        st.multiselect(
            "Interests", sorted(set(topic_tags) | set(interests)),
            format_func=lambda tag: tag.replace("_", " ").capitalize(),
            key="interest_input", on_change=update_preferences,
        )
        st.checkbox("Prefer project-based assessment", key="project_input", on_change=update_preferences)
        st.checkbox("Avoid final exam", key="exam_input", on_change=update_preferences)
        st.number_input(
            "Maximum credits", min_value=0.0, step=0.5, key="credit_cap_input", on_change=update_preferences,
        )

    chat_tab, graph_tab, planner_tab, what_if_tab = st.tabs(
        ["Chat", GRAPH_TAB, PLANNER_TAB, "What-if"],
        key="active_tab", on_change="rerun",
    )
    targets = sorted(catalog, key=option_labels.get)
    with graph_tab:
        st.subheader("Interactive Prerequisite Graph")
        if targets:
            default_target = next((key for key in targets if catalog[key].code == "AMA3602"), targets[0])
            target = st.selectbox(
                "Target subject", targets, format_func=option_labels.get,
                index=targets.index(default_target), key="target_subject_id",
            )
            graph, report = explain_prerequisites(target, profile)
            render_summary(report, labels)
            render_graph(graph)
            with st.expander("Graph sources"):
                render_sources(graph.source_ids)
        else:
            target = None
            st.info(f"No target subjects have a version for {year}.")

    with planner_tab:
        render_planner(profile, labels, f"{SEMESTERS[semester]}, {year}")
    with chat_tab:
        render_chat(profile, target, labels, {key: catalog[key] for key in targets})
    with what_if_tab:
        render_what_if(profile, labels, target)


if __name__ == "__main__":
    main()
