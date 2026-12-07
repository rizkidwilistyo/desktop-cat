"""Draws one frame into the window canvas (premultiplied BGRA, top-down rows)."""


def compose(canvas, cw, ch, frame, anchor_x, anchor_y, flip):
    """canvas: writable memoryview/bytearray of cw*ch*4 bytes, already cleared to zero."""
    f = frame
    if f.w == 0:
        return
    cell_x = anchor_x - f.cell_w // 2
    # left edge of the trimmed block; mirrored frames sit mirrored inside their cell
    x0 = cell_x + (f.cell_w - f.off_x - f.w if flip else f.off_x)
    y0 = anchor_y - f.baseline + f.off_y
    px = f.mirrored() if flip else f.px
    # clip horizontally
    sx0 = max(0, -x0)
    sx1 = min(f.w, cw - x0)
    if sx1 <= sx0:
        return
    row_bytes = f.w * 4
    n = (sx1 - sx0) * 4
    for y in range(f.h):
        dy = y0 + y
        if dy < 0 or dy >= ch:
            continue
        s = y * row_bytes + sx0 * 4
        d = (dy * cw + x0 + sx0) * 4
        canvas[d:d + n] = px[s:s + n]
