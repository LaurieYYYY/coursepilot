"""Shared data contracts for PolyU StudyMate services."""

from __future__ import annotations

from datetime import date
from enum import Enum
from math import isclose
from typing import Annotated, Literal, TypeAlias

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


ProfileChangePayload: TypeAlias = Annotated[
    SubjectListChange | SetInterests | SetAssessmentPreferences | SetCreditCap,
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


class ChatMessage(ContractModel):
    role: Literal["system", "user", "assistant"]
    content: str


ToolResult: TypeAlias = (
    ResolvedSubject | SubjectView | EvidenceBundle | EligibilityReport
    | GraphView | Recommendation | PlanReport | SimulationResult
)


class ChatResponse(ContractModel):
    answer: str
    source_ids: list[str]
    tool_results: list[ToolResult] | None = None
    needs_clarification: bool | None = None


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
