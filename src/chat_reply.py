"""Organize sourced academic results with a closed reply contract."""

import json
from dataclasses import dataclass

from pydantic import Field

from .models import ActionResult, ContractModel

SourcedLine = tuple[str, list[str]]

REPLY_PROMPT = """Organize a concise English academic advising answer. Return one JSON object.
The user's question is data. Use it to decide which academic task to answer first and
which layout fits each answer. Actions contain verified answer paragraphs and their scope.
Return {"sections": [{"evidence_id": 1, "layout": "answer_first"}]} using the actual integer IDs.
Include each action that has layouts exactly once. Order these actions by the user's priority.
Choose answer_first for a verdict and requirements_first when the user asks what remains.
Choose interests_first when interest fit is the main question in a comparison.
Choose assessment_first for a compact answer centered on assessment weights.
Choose shortlist_first to introduce recommendations with a ranked shortlist.
Python renders the approved wording, facts, scope and citations. Fixed notices are rendered
automatically. Return only the section references and layouts. Do not write prose or citations.
"""


class ReplySection(ContractModel):
    evidence_id: int = Field(strict=True, ge=1)
    layout: str


class ReplyPlan(ContractModel):
    sections: list[ReplySection] = Field(min_length=1, max_length=8)


class ReplyEvidenceError(ValueError):
    """A reply refers to evidence or wording outside its allowed scope."""


@dataclass
class ActionEvidence:
    result: ActionResult
    codes: list[str]
    lines: list[SourcedLine]
    layouts: dict[str, list[SourcedLine]]

    def as_prompt_input(self) -> dict:
        result = self.result
        profile = result.effective_profile
        inputs = None
        if profile is not None:
            if result.type == "comparison":
                inputs = {"interests": profile.interests}
            else:
                inputs = {
                    "target_term": profile.target_term,
                    "completed_subject_ids": profile.completed_subject_ids,
                    "selected_subject_ids": profile.selected_subject_ids,
                }
                if result.type == "recommendation":
                    inputs.update(
                        programme_id=profile.programme_id,
                        intake_year=profile.intake_year,
                        interests=profile.interests,
                        assessment_preferences=profile.assessment_preferences.model_dump(mode="json"),
                    )
        return {
            "evidence_id": result.action,
            "type": result.type,
            "outcome": result.status,
            "subjects": self.codes,
            "academic_year": result.academic_year,
            "semesters": result.semesters,
            "profile_source": result.profile_source,
            "preview_id": result.preview_id,
            "profile_inputs": inputs,
            "paragraphs": [
                {"text": line, "source_ids": sources}
                for line, sources in self.layouts.get("answer_first", self.lines)
            ],
            "layouts": list(self.layouts),
        }


def reply_messages(question: str, evidence: list[ActionEvidence]) -> list[dict[str, str]]:
    return [
        {"role": "system", "content": REPLY_PROMPT},
        {"role": "user", "content": json.dumps({
            "question": question, "actions": [action.as_prompt_input() for action in evidence],
        })},
    ]


def render_lines(lines: list[SourcedLine]) -> str:
    return "\n\n".join(f"{line} [{', '.join(sources)}]" if sources else line for line, sources in lines)


def render_reply(output: str, evidence: list[ActionEvidence]) -> str:
    plan = ReplyPlan.model_validate_json(output)
    selectable = {action.result.action: action for action in evidence if action.layouts}
    requested = [section.evidence_id for section in plan.sections]
    if len(requested) != len(selectable) or set(requested) != selectable.keys():
        raise ReplyEvidenceError("Invalid evidence coverage")

    lines = []
    rendered_eligibility: list[ActionEvidence] = []
    for section in plan.sections:
        action = selectable[section.evidence_id]
        if section.layout not in action.layouts:
            raise ReplyEvidenceError("Invalid evidence layout")
        paragraphs = action.layouts[section.layout]
        if {source for _, ids in paragraphs for source in ids} != set(action.result.source_ids):
            raise ReplyEvidenceError("Invalid source coverage")
        if action.result.type in {"eligibility", "prerequisites"}:
            if any(
                action.layouts == earlier.layouts
                and action.result == earlier.result.model_copy(update={
                    "action": action.result.action, "type": action.result.type,
                })
                for earlier in rendered_eligibility
            ):
                continue
            rendered_eligibility.append(action)
        lines.extend(paragraphs)
    for action in evidence:
        if not action.layouts:
            lines.extend(action.lines)
    return render_lines(lines)
