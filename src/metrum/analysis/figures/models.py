from dataclasses import dataclass, field
from enum import Enum


class FigureCategory(Enum):
    SOUND = "sound"
    REPETITION = "repetition"
    IMAGERY = "imagery"


@dataclass(frozen=True)
class FigureSpan:
    line_number: int
    start: int
    end: int


@dataclass
class StyleFigure:
    figure_type: str
    label: str
    category: FigureCategory
    description: str
    excerpt: str
    verse_indexes: list[int]
    line_numbers: list[int]
    stanza_index: int | None = None
    confidence: str = "certain"
    spans: list[FigureSpan] = field(default_factory=list)


@dataclass
class FiguresAnalysis:
    figures: list[StyleFigure] = field(default_factory=list)
    counts_by_category: dict[str, int] = field(default_factory=dict)
