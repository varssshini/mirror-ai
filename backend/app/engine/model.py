"""Data model shared by the engine stages. Everything is JSON-serialisable so a job
can be re-rendered later (e.g. after the user edits a translation) without
re-analysing the PDF or calling the AI again."""
from __future__ import annotations

import re
from dataclasses import asdict, dataclass, field
from typing import Optional

Rect = tuple[float, float, float, float]


@dataclass
class Word:
    text: str
    bbox: Rect
    size: float
    bold: bool = False
    italic: bool = False
    color: int = 0  # 0xRRGGBB
    font: str = ""
    cell: int = -1


@dataclass
class Line:
    words: list[Word]
    bbox: Rect
    baseline: float
    size: float
    cell: int = -1

    @property
    def text(self) -> str:
        return " ".join(w.text for w in self.words)


@dataclass
class Paragraph:
    id: str
    page: int
    bbox: Rect                     # union of the original lines
    avail: Rect                    # how far the translation may grow (free space around it)
    source: str                    # text with inline <b>/<i> tags
    lines: list[dict]              # [{bbox, baseline}] of the original lines
    size: float                    # dominant font size (pt)
    bold: bool = False
    italic: bool = False
    color: int = 0
    family: str = "serif"          # serif | sans | mono
    font: str = ""                 # original font name (digital PDFs)
    align: str = "left"            # left | center | right | justify
    indent: float = 0.0            # first-line indent (pt)
    pitch: float = 0.0             # baseline-to-baseline distance (pt)
    cell: Optional[Rect] = None    # table cell this paragraph lives in
    translate: bool = True         # False for numbers-only / symbols-only blocks
    target: Optional[str] = None   # translated text (with tags)
    edited: bool = False           # target was edited by a person
    flags: list[str] = field(default_factory=list)
    rich: Optional[dict] = None
    fit: dict = field(default_factory=dict)  # result of typesetting: size, lines, overflow


@dataclass
class Page:
    number: int
    width: float
    height: float
    kind: str                      # digital | scanned | image_only
    paragraphs: list[Paragraph] = field(default_factory=list)
    cells: list[Rect] = field(default_factory=list)
    rules: list[Rect] = field(default_factory=list)  # table/border line segments (pt)
    protected: list[Rect] = field(default_factory=list)  # Dutch letterhead bands
    skipped_lines: int = 0         # rotated text etc. that is left untouched


@dataclass
class DocModel:
    pages: list[Page]
    source_lang: str = "auto"
    target_lang: str = "en"
    retype_all: bool = False       # layout check: retype scans too, to test the typesetting

    def paragraphs(self):
        for p in self.pages:
            yield from p.paragraphs

    def to_json(self) -> dict:
        d = asdict(self)
        for page in d["pages"]:
            if not page["protected"]: page.pop("protected")
        return d

    @staticmethod
    def from_json(d: dict) -> "DocModel":
        pages = []
        for pd in d["pages"]:
            paras = [Paragraph(**{**pp, "bbox": tuple(pp["bbox"]), "avail": tuple(pp["avail"]),
                                  "cell": tuple(pp["cell"]) if pp.get("cell") else None})
                     for pp in pd["paragraphs"]]
            pages.append(Page(number=pd["number"], width=pd["width"], height=pd["height"], kind=pd["kind"],
                              paragraphs=paras, cells=[tuple(c) for c in pd.get("cells", [])],
                              rules=[tuple(r) for r in pd.get("rules", [])],
                              skipped_lines=pd.get("skipped_lines", 0), protected=[tuple(r) for r in pd.get("protected", [])]))
        return DocModel(pages=pages, source_lang=d.get("source_lang", "auto"), target_lang=d.get("target_lang", "en"),
                        retype_all=d.get("retype_all", False))


_NORM = re.compile(r"</?[bi]>|\s+")


def retyped(p: "Paragraph", page_kind: str, retype_all: bool = False) -> bool:
    """Is this paragraph erased and typeset again?

    Digital pages: always (the text is exact). Scanned pages: only when the words
    actually change. Numbers, dates, names, signatures and OCR noise keep the scan's
    own pixels, which are more faithful than the OCR layer's reading of them."""
    if p.edited or retype_all:
        return True
    if p.fit.get("layout_deferred"):
        return False
    if page_kind != "scanned":
        return True
    if not (p.translate and p.target):
        return False
    return _NORM.sub("", p.target).lower() != _NORM.sub("", p.source).lower()
