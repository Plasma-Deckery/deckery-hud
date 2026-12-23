"""Callout labels from a config that span several lines ("\\n") or are too
long for the room beside the controller: they wrap inside the HUD, line up
on their anchor side, and push the rows below them down instead of running
into them. Needs cairo/Pango — run in the `deckery` distrobox."""

import copy

import cairo
import numpy as np

import theme

from helpers import _txt, _txt_size, capture_text_boxes
from layout import HUD_W, HUD_H, _AX_L
from render_sample import SAMPLES
from callouts import draw_callouts, _Callout, _callouts

LONG = "Space — hold to pan the canvas while the left stick moves the pointer"


def _surface(w=400, h=200):
    surf = cairo.ImageSurface(cairo.FORMAT_ARGB32, w, h)
    cr = cairo.Context(surf)
    cr.set_source_rgba(1, 1, 1, 1)
    return surf, cr


def _ink_rows(surf):
    surf.flush()
    a = np.ndarray((surf.get_height(), surf.get_stride() // 4, 4), np.uint8, surf.get_data())
    return a[:, :surf.get_width(), 3] > 0


def _overlap(a, b):
    ax, ay, aw, ah = a
    bx, by, bw, bh = b
    return ax < bx + bw and bx < ax + aw and ay < by + bh and by < ay + ah


def test_right_aligned_lines_end_flush_at_the_anchor():
    surf, cr = _surface()
    _txt(cr, 300, 100, "L2: Shift\n(stick ←→ scrolls sideways)", 13, ha="right", va="first")
    ink = _ink_rows(surf)
    rows = np.flatnonzero(ink.any(axis=1))
    # Split the ink at the blank gap between the two lines.
    gap = np.flatnonzero(np.diff(rows) > 1)
    assert len(gap) == 1, "expected two separate lines of ink"
    first, second = rows[: gap[0] + 1], rows[gap[0] + 1:]
    right = [np.flatnonzero(ink[r].any(axis=0)).max() for r in (first, second)]
    assert abs(right[0] - right[1]) <= 2      # both lines end at the anchor
    assert max(right) <= 300


def test_first_line_sits_on_the_row():
    """va="first": the first line is centred on y, as a one-line label is,
    and the rest hangs below it."""
    one_surf, one = _surface()
    _txt(one, 50, 100, "L2: Shift", 13, va="mid")
    two_surf, two = _surface()
    _txt(two, 50, 100, "L2: Shift\n(more)", 13, va="first")
    a, b = _ink_rows(one_surf), _ink_rows(two_surf)
    assert np.flatnonzero(a.any(axis=1)).min() == np.flatnonzero(b.any(axis=1)).min()
    assert np.flatnonzero(b.any(axis=1)).max() > np.flatnonzero(a.any(axis=1)).max()


def test_long_text_wraps_to_max_w():
    _surf, cr = _surface()
    w1, h1 = _txt_size(cr, LONG, 13)
    w2, h2 = _txt_size(cr, LONG, 13, max_w=180)
    assert w1 > 180 and w2 <= 180
    assert h2 > h1
    # Without max_w nothing changes.
    assert _txt_size(cr, LONG, 13, max_w=None) == (w1, h1)


def _boxes(state):
    surf = cairo.ImageSurface(cairo.FORMAT_ARGB32, HUD_W, HUD_H)
    cr = cairo.Context(surf)
    with capture_text_boxes() as cap:
        draw_callouts(cr, state)
    return list(zip(cap.texts, cap.boxes))


def test_classic_multiline_labels_stay_inside_and_apart():
    boxes = _boxes(SAMPLES["multiline_labels"])
    texts = [t for t, _b in boxes]
    assert any("\n" in t for t in texts)
    assert any(LONG in t for t in texts)
    for text, (x, y, w, h) in boxes:
        assert x >= 0 and x + w <= HUD_W, f"{text!r} runs off the HUD"
    for i, (ta, a) in enumerate(boxes):
        for tb, b in boxes[i + 1:]:
            assert not _overlap(a, b), f"{ta!r} overlaps {tb!r}"


def test_multiline_row_pushes_the_next_one_down():
    def rows(first_action):
        surf = cairo.ImageSurface(cairo.FORMAT_ARGB32, HUD_W, HUD_H)
        cr = cairo.Context(surf)
        entries = [_Callout(100, 300, 100, "L1", first_action, bound=True),
                   _Callout(110, 300, 110, "L2", "Shift", bound=True)]
        with capture_text_boxes() as cap:
            _callouts(cr, entries, "left", _AX_L, max_w=_AX_L - 22)
        return dict(zip(cap.texts, cap.boxes))

    one = rows("Ctrl")
    two = rows("Ctrl\n(with wheel: zoom)")
    gap_one = one["L2: Shift"][1] - one["L1: Ctrl"][1]
    gap_two = two["L2: Shift"][1] - two["L1: Ctrl\n(with wheel: zoom)"][1]
    extra_line = _txt_size(cairo.Context(cairo.ImageSurface(cairo.FORMAT_ARGB32, 1, 1)),
                           "Ag", 10)[1]
    assert gap_two >= gap_one + extra_line - 1
    assert not _overlap(two["L2: Shift"], two["L1: Ctrl\n(with wheel: zoom)"])


def test_one_line_labels_lay_out_as_before():
    """No label here needs a second line, so nothing moves: the row y and
    width of every label is what one-line text at that row always gave."""
    state = copy.deepcopy(SAMPLES["layer_override_and_combo"])
    for text, (x, y, w, h) in _boxes(state):
        assert "\n" not in text
        _surf, cr = _surface()
        assert (w, h) == _txt_size(cr, text, 10)


def test_conflict_underline_spans_the_last_line_only():
    """A multi-line label that is both an app override and modifier-unlocked
    gets its amber underline under its last line, as wide as that line."""
    surf = cairo.ImageSurface(cairo.FORMAT_ARGB32, HUD_W, HUD_H)
    cr = cairo.Context(surf)
    label = "Undo with the stick\n(hold)"
    e = _Callout(100, 300, 100, "←", label, bound=True, layer_override=True, active_mod=True)
    _callouts(cr, [e], "right", 400, max_w=300)
    surf.flush()
    a = np.ndarray((HUD_H, surf.get_stride() // 4, 4), np.uint8, surf.get_data())[:, :HUD_W]
    # The underline is the only thing drawn in the modifier colour (the text
    # is in the layer colour). Cairo stores premultiplied BGRA; the line is
    # thin and antialiased, so compare un-premultiplied colour.
    alpha = a[..., 3].astype(float)
    seen = alpha > 60
    rgb = np.zeros(a.shape[:2] + (3,))
    for i, ch in enumerate((2, 1, 0)):
        rgb[..., i][seen] = a[..., ch][seen] * 255.0 / alpha[seen]
    want = np.array(theme.current().modifier) * 255
    amber = seen & (np.abs(rgb - want).max(axis=2) <= 30)
    ys, xs = np.nonzero(amber)
    assert len(xs), "no underline drawn"
    _surf, m = _surface()
    first_w, first_h = _txt_size(m, "Undo with the stick", 10)
    last_w = _txt_size(m, "(hold)", 10)[0]
    assert abs((xs.max() - xs.min() + 1) - last_w) <= 2   # as wide as the last line
    assert ys.min() > 100 + first_h / 2                     # below the first line
