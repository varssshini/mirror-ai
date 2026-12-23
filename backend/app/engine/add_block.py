"""Add a new text block (segment) to a page, for the rich editor's "Add block".

The block is an ordinary paragraph with no original lines (so nothing is erased under it), an empty source and a rich
text dict. It is typeset, exported to PDF and to Word exactly like an edited block. Its id starts with "added-"."""
import statistics
import uuid
from collections import Counter

from .model import DocModel, Paragraph
from .rich_editor import validate_edit

ADDED_PREFIX = "added-"
FROZEN: set = set()        # language codes where adding a block is switched off (French was enabled on request in V20)


def is_added(p: Paragraph) -> bool:
    return p.id.startswith(ADDED_PREFIX)


def make_block(model: DocModel, page: int, fx: float = 0.5, fy: float = 0.5, text: str = "New text") -> Paragraph:
    """Create the block, append it to the page and return it. fx, fy: where the block's top-left corner goes, as a
    fraction (0..1) of the page width / height. Raises ValueError if the block cannot go there."""
    from ..languages.features import advanced, editor_page
    if not advanced(model.source_lang, model.target_lang) or {model.source_lang, model.target_lang} & FROZEN:
        raise ValueError("Adding a block is not available for this language pair.")
    if not isinstance(page, int) or not 0 <= page < len(model.pages):
        raise ValueError("No such page.")
    if not isinstance(text, str) or not text.strip() or len(text) > 5000:
        raise ValueError("The new block needs some text.")
    pm = model.pages[page]
    peers = [p for p in pm.paragraphs if p.size and not (p.rich and p.rich.get("deleted"))]
    size = round(statistics.median(p.size for p in peers), 1) if peers else 11.0
    size = max(6.0, min(24.0, size))
    family = Counter(p.family for p in peers).most_common(1)[0][0] if peers else "serif"
    w = min(220.0, pm.width * 0.4)
    h = size * 1.15 * 2 + 2
    x0 = max(0.0, min(pm.width - w, float(fx) * pm.width))
    y0 = max(0.0, min(pm.height - h, float(fy) * pm.height))
    box = [x0, y0, x0 + w, y0 + h]
    p = Paragraph(id=f"{ADDED_PREFIX}{page}-{uuid.uuid4().hex[:8]}", page=page, bbox=tuple(box), avail=tuple(box),
                  source="", lines=[], size=size, family=family, align="left", pitch=size * 1.15,
                  target=text, translate=True, edited=True)
    import html
    p.rich = validate_edit({"rich": {"html": html.escape(text), "box": box, "size": size, "spacing": 1.15, "indent": 0,
                                     "family": family, "align": "left", "color": 0, "bold": False, "italic": False,
                                     "deleted": False}}, p, editor_page(model, pm))
    pm.paragraphs.append(p)
    return p
