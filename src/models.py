"""Shared data contracts for PolyU StudyMate services."""

from __future__ import annotations

from datetime import date
from enum import Enum
from math import isclose
from typing import Annotated, Literal, TypeAlias
from uuid import uuid4

from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    JsonValue,
    RootModel,
    StringConstraints,
    model_validator,
)


SubjectID = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1)]
AcademicYear = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1)]
Semester: TypeAlias = Literal["S1", "S2", "S3"]
Credits = Annotated[float, Field(ge=0)]
NonEmptyText = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1)]
TopicTag = Annotated[str, StringConstraints(pattern=r"^[a-z][a-z0-9]*(?:_[a-z0-9]+)*$")]


class ContractModel(BaseModel):
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)


class AliasRelation(str, Enum):
    PREVIOUS_CODE = "previous_code"
    OFFICIAL_EQUIVALENCE = "official_equivalence"
    PREREQUISITE_ALTERNATIVE = "prerequisite_alternative"


class OfferingStatus(str, Enum):
    OFFERED = "offered"
    NOT_OFFERED = "not_offered"
    UNKNOWN = "unknown"


class EligibilityStatus(str, Enum):
    ELIGIBLE = "eligible"
    INELIGIBLE = "ineligible"
    UNKNOWN = "unknown"


class AllExpr(ContractModel):
    all: list[RuleExpr]


class AnyExpr(ContractModel):
    any: list[RuleExpr] = Field(min_length=1)


class CourseExpr(ContractModel):
    course: SubjectID


class UnverifiedConditionExpr(ContractModel):
    """A documented condition whose interpretation or satisfaction is unknown."""

    unverified_condition: NonEmptyText
    source_ids: list[str] = Field(min_length=1)


RuleExpr: TypeAlias = AllExpr | AnyExpr | CourseExpr | UnverifiedConditionExpr


class Subject(ContractModel):
    subject_id: SubjectID
    canonical_title: str
    reference_code: NonEmptyText | None = None


class SubjectVersion(ContractModel):
    subject_id: SubjectID
    academic_year: AcademicYear
    code: str
    title: str
    offering_department: str | None
    credits: Credits | None
    source_ids: list[str]
    verification_status: str


class SubjectContent(ContractModel):
    subject_id: SubjectID
    academic_year: AcademicYear
    summary_en: NonEmptyText
    topic_tags: list[TopicTag] = Field(min_length=1)
    source_ids: list[str] = Field(min_length=1)

    @model_validator(mode="after")
    def check_unique_tags(self) -> SubjectContent:
        if len(set(self.topic_tags)) != len(self.topic_tags):
            raise ValueError("duplicate topic_tags")
        return self


class SubjectAlias(ContractModel):
    from_code: str
    to_subject_id: SubjectID
    relation_type: AliasRelation
    effective_year: AcademicYear
    source_ids: list[str]
    verified: bool


class SubjectRule(ContractModel):
    """Each null field is unknown. A whole-field {"all": []} with verified=True
    records the explicit absence of that restriction.
    """

    subject_id: SubjectID
    academic_year: AcademicYear
    prerequisite_expr: RuleExpr | None
    exclusion_expr: RuleExpr | None
    corequisite_expr: RuleExpr | None
    source_ids: list[str]
    verified: bool


class AssessmentComponent(ContractModel):
    type: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1)]
    weight_pct: float = Field(ge=0, le=100)


class Assessment(ContractModel):
    subject_id: SubjectID
    academic_year: AcademicYear
    components: list[AssessmentComponent]
    source_ids: list[str]

    @model_validator(mode="after")
    def check_total_weight(self) -> Assessment:
        total = sum(component.weight_pct for component in self.components)
        if not isclose(total, 100, rel_tol=0, abs_tol=1e-6):
            raise ValueError("Assessment component weights must total 100 percent")
        return self


class Offering(ContractModel):
    subject_id: SubjectID
    academic_year: AcademicYear
    semester: Literal["S1", "S2", "S3"]
    status: OfferingStatus
    source_ids: list[str]
    verified: bool


class ProgrammeRule(ContractModel):
    programme_id: str
    intake_year: AcademicYear
    requirements: dict[str, JsonValue]
    source_ids: list[str]
    verified: bool


class SourceRef(ContractModel):
    source_id: str
    url_or_document: str
    document_title: str
    academic_year: AcademicYear
    page_or_section: str
    access_level: str
    checked_at: date


class AssessmentPreferences(ContractModel):
    prefer_project_based: bool
    avoid_final_exam: bool


class StudentProfile(ContractModel):
    programme_id: str
    intake_year: AcademicYear
    target_term: str
    completed_subject_ids: list[SubjectID]
    selected_subject_ids: list[SubjectID]
    max_credits: Credits
    interests: list[str]
    assessment_preferences: AssessmentPreferences


class ResolvedSubject(ContractModel):
    subject_id: SubjectID
    matched_value: str
    match_type: str
    display_code: str
    academic_year: AcademicYear
    is_ambiguous: bool
    source_ids: list[str]


SubjectCoverage: TypeAlias = Literal["version_available", "version_missing", "rule_reference_only"]


class SubjectIdentityMatch(ResolvedSubject):
    """A matched identity with its coverage for the requested year."""

    coverage: SubjectCoverage
    title: str


class SubjectView(ContractModel):
    version: SubjectVersion
    assessment: Assessment | None
    rules: SubjectRule | None
    source_ids: list[str]
    content: SubjectContent | None = None


class EvidenceSnippet(ContractModel):
    text: str
    source_ids: list[str]


class EvidenceBundle(ContractModel):
    snippets: list[EvidenceSnippet]


ProofResult: TypeAlias = Literal["satisfied", "missing", "unknown"]
GraphNodeStatus: TypeAlias = Literal["satisfied", "missing", "unknown", "completed"]


class ProofStep(ContractModel):
    rule_or_node_id: str
    operation: str
    inputs: list[str]
    result: ProofResult
    evidence_subject_ids: list[SubjectID]
    source_ids: list[str]
    condition_text: str | None = None


class EligibilityReport(ContractModel):
    subject_id: SubjectID
    status: EligibilityStatus
    reason_codes: list[str]
    missing_prerequisites: list[SubjectID]
    conflicts: list[SubjectID]
    proof_trace: list[ProofStep]
    source_ids: list[str]


class GraphNode(ContractModel):
    id: str
    label: str
    subject_id: SubjectID | None = None
    source_ids: list[str] = Field(default_factory=list)


class GraphEdge(ContractModel):
    source: str
    target: str


class GraphView(ContractModel):
    nodes: list[GraphNode]
    edges: list[GraphEdge]
    node_statuses: dict[str, GraphNodeStatus]
    operator_nodes: dict[str, Literal["all", "any"]]
    legend: dict[GraphNodeStatus, str]
    academic_year: AcademicYear
    source_ids: list[str]


class Recommendation(ContractModel):
    subject_id: SubjectID
    code: str
    eligibility: EligibilityStatus
    offering_status: OfferingStatus
    score: float
    score_breakdown: dict[str, float]
    reasons: list[str]
    source_ids: list[str]


class PlanReport(ContractModel):
    selected_subject_ids: list[SubjectID]
    total_credits: Credits | None
    credit_cap: Credits
    status: Literal["valid", "invalid", "unknown"]
    violations: list[str]
    warnings: list[str]
    per_subject_reports: list[EligibilityReport]
    source_ids: list[str] = Field(default_factory=list)


class SubjectListChange(ContractModel):
    type: Literal[
        "add_completed_subject",
        "remove_completed_subject",
        "add_selected_subject",
        "remove_selected_subject",
    ]
    subject_id: SubjectID


class SetInterests(ContractModel):
    type: Literal["set_interests"]
    interests: list[str]


class SetAssessmentPreferences(ContractModel):
    type: Literal["set_assessment_preferences"]
    assessment_preferences: AssessmentPreferences


class SetCreditCap(ContractModel):
    type: Literal["set_credit_cap"]
    max_credits: Credits


class UpdatePreferences(ContractModel):
    """A partial update applied atomically to the current preferences."""

    type: Literal["update_preferences"]
    interests: list[TopicTag] | None = Field(default=None, exclude_if=lambda value: value is None)
    prefer_project_based: bool | None = Field(default=None, strict=True, exclude_if=lambda value: value is None)
    avoid_final_exam: bool | None = Field(default=None, strict=True, exclude_if=lambda value: value is None)
    max_credits: float | None = Field(default=None, strict=True, ge=0, exclude_if=lambda value: value is None)

    @model_validator(mode="after")
    def check_changes(self) -> UpdatePreferences:
        supplied = self.model_fields_set.intersection(PREFERENCE_FIELDS)
        if not supplied:
            raise ValueError("Specify at least one interest, assessment preference, or credit limit")
        for field in PREFERENCE_FIELDS:
            if field in supplied and getattr(self, field) is None:
                raise ValueError(f"Specify a value for {field} or omit the field")
        return self


PreferenceField: TypeAlias = Literal["interests", "prefer_project_based", "avoid_final_exam", "max_credits"]
PREFERENCE_FIELDS: dict[PreferenceField, str] = {
    "interests": "Interests",
    "prefer_project_based": "Prefer project-based assessment",
    "avoid_final_exam": "Avoid final exam",
    "max_credits": "Maximum credits",
}


ProfileChangePayload: TypeAlias = Annotated[
    SubjectListChange | SetInterests | SetAssessmentPreferences | SetCreditCap | UpdatePreferences,
    Field(discriminator="type"),
]


class ProfileChange(RootModel[ProfileChangePayload]):
    """One typed update, serialized as an object with a type discriminator."""


class EligibilityDelta(ContractModel):
    subject_id: SubjectID
    before: EligibilityStatus | None
    after: EligibilityStatus | None


class RecommendationDelta(ContractModel):
    subject_id: SubjectID
    before: Recommendation | None
    after: Recommendation | None
    before_rank: int | None = Field(default=None, ge=1)
    after_rank: int | None = Field(default=None, ge=1)


class GraphDelta(ContractModel):
    subject_id: SubjectID
    before: GraphView | None
    after: GraphView | None


class SimulationResult(ContractModel):
    updated_profile: StudentProfile
    eligibility_deltas: list[EligibilityDelta]
    recommendation_deltas: list[RecommendationDelta]
    plan_report: PlanReport
    graph_deltas: list[GraphDelta] | None = None


class ProfilePreview(ContractModel):
    preview_id: str = Field(default_factory=lambda: uuid4().hex)
    base_profile: StudentProfile
    change: ProfileChange
    graph_subject_id: SubjectID | None = None
    result: SimulationResult
    refreshed: bool = False
    proposed_subject: SubjectIdentityMatch | None = None
    chat_target_subject_id: SubjectID | None = None
    plan_before: PlanReport | None = None
    interests_without_tags: list[TopicTag] = Field(default_factory=list)

    def is_current(self, profile: StudentProfile, graph_subject_id: str | None) -> bool:
        return self.base_profile == profile and self.graph_subject_id == graph_subject_id


ChatTask: TypeAlias = Literal[
    "lookup", "credits", "syllabus", "assessment", "comparison", "offering",
    "eligibility", "prerequisites", "recommendation",
    "propose_completed", "correct_completed_proposal", "propose_remove_completed",
]

SubjectQuery = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=200)]
ActionNumber = Annotated[int, Field(strict=True, ge=1, le=8)]
ActionYear = Annotated[str, StringConstraints(pattern=r"^[0-9]{4}/[0-9]{2}$")]
SubjectQueries = Annotated[list[SubjectQuery], Field(max_length=8)]
ActionSemesters = Annotated[list[Semester], Field(max_length=3)]


class ConfirmedProfile(ContractModel):
    kind: Literal["confirmed"] = "confirmed"


class PendingPreviewInput(ContractModel):
    kind: Literal["pending_preview"]


class ActionPreviewInput(ContractModel):
    kind: Literal["action_preview"]
    action: ActionNumber


class HypotheticalProfile(ContractModel):
    kind: Literal["hypothetical"]
    add_completed: SubjectQueries = Field(default_factory=list)
    remove_completed: SubjectQueries = Field(default_factory=list)

    @model_validator(mode="after")
    def require_changes(self) -> HypotheticalProfile:
        if not (self.add_completed or self.remove_completed):
            raise ValueError("Specify subjects to assume completed or removed")
        return self


ProfileInput: TypeAlias = Annotated[
    ConfirmedProfile | PendingPreviewInput | ActionPreviewInput | HypotheticalProfile,
    Field(discriminator="kind"),
]


class AcademicAction(ContractModel):
    academic_year: ActionYear | None = None
    depends_on: list[ActionNumber] = Field(default_factory=list, max_length=7)


class SubjectAction(AcademicAction):
    type: Literal["lookup", "credits", "syllabus", "assessment"]
    subjects: SubjectQueries = Field(default_factory=list)


class CompareAction(AcademicAction):
    type: Literal["comparison"]
    subjects: SubjectQueries = Field(default_factory=list)
    match_interests: bool = False


class OfferingAction(AcademicAction):
    type: Literal["offering"]
    subjects: SubjectQueries = Field(default_factory=list)
    semesters: ActionSemesters = Field(default_factory=list)
    use_profile_term: bool = False


class EligibilityAction(AcademicAction):
    type: Literal["eligibility", "prerequisites"]
    subjects: SubjectQueries = Field(default_factory=list)
    semesters: ActionSemesters = Field(default_factory=list)
    use_profile_term: bool = False
    profile: ProfileInput = Field(default_factory=ConfirmedProfile)


class RecommendationAction(AcademicAction):
    type: Literal["recommendation"]
    semesters: ActionSemesters = Field(default_factory=list)
    use_profile_term: bool = False
    profile: ProfileInput = Field(default_factory=ConfirmedProfile)


class CompletionAction(AcademicAction):
    type: Literal["propose_completed", "correct_completed_proposal", "propose_remove_completed"]
    subject: SubjectQuery | None = None


class PreferenceAction(AcademicAction):
    type: Literal["propose_preferences"]
    changes: UpdatePreferences | None = None
    clarify: list[PreferenceField] = Field(default_factory=list)

    @model_validator(mode="after")
    def check_proposal(self) -> PreferenceAction:
        if self.changes is None and not self.clarify:
            raise ValueError("Specify the preference changes or the fields that need clarification")
        return self


class UnsupportedAction(ContractModel):
    type: Literal["unsupported"]


Action: TypeAlias = Annotated[
    SubjectAction | CompareAction | OfferingAction | EligibilityAction | RecommendationAction
    | CompletionAction | PreferenceAction | UnsupportedAction, Field(discriminator="type"),
]


class NewActionPlan(ContractModel):
    mode: Literal["new"]
    actions: list[Action] = Field(min_length=1, max_length=8)

    @model_validator(mode="after")
    def check_preferences_batch(self) -> NewActionPlan:
        if sum(isinstance(action, PreferenceAction) for action in self.actions) > 1:
            raise ValueError("Include all requested preference fields in one propose_preferences action")
        return self


class TaskUpdates(ContractModel):
    subjects: Annotated[SubjectQueries, Field(min_length=1)] | None = None
    academic_year: ActionYear | None = None
    semesters: Annotated[ActionSemesters, Field(min_length=1)] | None = None
    use_profile_term: Literal[True] | None = None
    profile: ProfileInput | None = None


class ContinueActionPlan(ContractModel):
    mode: Literal["continue", "revise"]
    updates: TaskUpdates


class ActionPlan(RootModel[Annotated[NewActionPlan | ContinueActionPlan, Field(discriminator="mode")]]):
    pass


class BoundPreview(ContractModel):
    kind: Literal["pending_preview"] = "pending_preview"
    preview_id: str


class ResolvedHypothesis(ContractModel):
    kind: Literal["hypothetical"] = "hypothetical"
    add_completed: list[SubjectIdentityMatch] = Field(default_factory=list)
    remove_completed: list[SubjectIdentityMatch] = Field(default_factory=list)


EffectiveProfileSource: TypeAlias = Annotated[
    ConfirmedProfile | BoundPreview | ResolvedHypothesis, Field(discriminator="kind"),
]
TaskField: TypeAlias = Literal["subjects", "academic_year", "semesters", "profile"]


class PendingTask(ContractModel):
    action: Action
    targets: list[SubjectIdentityMatch] = Field(default_factory=list)
    academic_year: AcademicYear | None = None
    semesters: ActionSemesters = Field(default_factory=list)
    profile: EffectiveProfileSource | None = None
    missing: list[TaskField] = Field(default_factory=list)


class ChatResultSummary(ContractModel):
    source_ids: list[str] = Field(default_factory=list)
    eligibility_status: EligibilityStatus | None = None
    used_pending_preview: bool = False
    needs_clarification: bool = False


class ConversationState(ContractModel):
    targets: list[SubjectIdentityMatch] = Field(default_factory=list)
    academic_year: AcademicYear | None = None
    semester: Semester | None = None
    task: ChatTask | None = None
    last_result: ChatResultSummary = Field(default_factory=ChatResultSummary)
    pending_task: PendingTask | None = None
    last_task: PendingTask | None = None

    @property
    def target(self) -> SubjectIdentityMatch | None:
        return self.targets[0] if len(self.targets) == 1 else None


class ChatMessage(ContractModel):
    role: Literal["system", "user", "assistant"]
    content: str


ToolResult: TypeAlias = (
    ResolvedSubject | SubjectView | EvidenceBundle | EligibilityReport
    | GraphView | Recommendation | PlanReport | SimulationResult | Offering
)


class ActionResult(ContractModel):
    action: int
    type: str
    status: Literal["succeeded", "clarification", "failed", "skipped"]
    academic_year: AcademicYear | None = None
    semesters: list[Semester] = Field(default_factory=list)
    subject_ids: list[SubjectID] = Field(default_factory=list)
    profile_source: Literal["confirmed", "pending_preview", "hypothetical"] | None = None
    preview_id: str | None = None
    effective_profile: StudentProfile | None = None
    tool_results: list[ToolResult] = Field(default_factory=list)
    source_ids: list[str] = Field(default_factory=list)
    issue: str | None = None


class ReplyGeneration(ContractModel):
    status: Literal["generated", "fallback"]
    template_answer: str
    reason: Literal["service_error", "invalid_reply", "invalid_evidence"] | None = None


class ChatResponse(ContractModel):
    answer: str
    source_ids: list[str]
    tool_results: list[ToolResult] | None = None
    needs_clarification: bool | None = None
    conversation: ConversationState | None = None
    profile_preview: ProfilePreview | None = None
    clear_profile_preview: bool = False
    action_plan: ActionPlan | None = None
    action_results: list[ActionResult] = Field(default_factory=list)
    reply_generation: ReplyGeneration | None = None


class SyntheticFixture(ContractModel):
    """Load the shared synthetic scenario with model_validate_json()."""

    synthetic: Literal[True]
    description: str
    subjects: list[Subject]
    subject_versions: list[SubjectVersion]
    subject_contents: list[SubjectContent] = []
    subject_aliases: list[SubjectAlias]
    subject_rules: list[SubjectRule]
    assessments: list[Assessment]
    offerings: list[Offering]
    source_refs: list[SourceRef]
    profile: StudentProfile
    profile_change: ProfileChange
