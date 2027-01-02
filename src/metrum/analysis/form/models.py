from dataclasses import dataclass, field
from enum import Enum

from metrum.core.models import Caesura, DieresisCandidate, Hiatus


class IssueSeverity(Enum):
    ERROR = "error"
    WARNING = "warning"


class IssueCategory(Enum):
    STRUCTURE = "structure"
    METER = "meter"
    RHYME = "rhyme"
    GENDER = "gender"
    HIATUS = "hiatus"
    CAESURA = "caesura"


@dataclass
class FormIssue:
    category: IssueCategory
    severity: IssueSeverity
    message: str
    stanza_index: int | None = None
    verse_index: int | None = None
    line_number: int | None = None
    start: int | None = None
    end: int | None = None


@dataclass
class FormAnalysis:
    detected_form_id: str
    detected_form_label: str
    detected_meter_label: str
    dominant_syllables: int | None
    stanza_structure: list[int]
    total_verses: int

    target_form: str
    target_form_label: str
    target_meter: str | int
    target_meter_label: str
    target_rules_summary: str
    is_active_target: bool

    is_valid: bool
    issues: list[FormIssue] = field(default_factory=list)
    expected_syllables_by_line: dict[int, int] = field(default_factory=dict)
    hiatuses: list[Hiatus] = field(default_factory=list)
    caesuras: list[Caesura] = field(default_factory=list)
    dieresis_candidates: list[DieresisCandidate] = field(default_factory=list)


@dataclass(frozen=True)
class FormSpec:
    """Description d'une forme poétique supportée par ``metrum``."""

    form_id: str
    label: str
    rules_summary: str
    fixed_syllables: tuple[int, ...] | None = None
    expected_stanzas: tuple[tuple[int, ...], ...] | None = None
    uniform_stanza_size: int | None = None
    check_gender_alternation: bool = False
