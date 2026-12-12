import re
import sys
import unicodedata
from bisect import bisect_right
from collections import Counter, defaultdict
from pathlib import Path

from pypdf import PdfReader

from .contracts import DEFAULTS, compact


def normalize_text(value):
    value = value.replace("\r\n", "\n").replace("\r", "\n").replace("\0", "\ufffd")
    return unicodedata.normalize("NFC", re.sub(r"[\x01-\x08\x0b\x0c\x0e-\x1f\x7f]", "", value))


def prose(value):
    clean = re.sub(r"[\u00ad\u200b\ufeff]", "", normalize_text(value))
    return re.sub(r"[^\S\n]+", " ", clean).strip()


def point(matrix, x, y):
    a, b, c, d, e, f = matrix
    return round(a * x + c * y + e, 1), round(b * x + d * y + f, 1)


def covers(spans, low, high):
    for start, end in sorted(spans):
        if start > low + 0.2:
            break
        low = max(low, end)
        if low >= high - 0.2:
            return True
    return False


def table_grids(horizontal, vertical):
    for (left, right), levels in horizontal.items():
        columns = [(x, spans) for x, spans in vertical.items() if left <= x <= right]
        if len(levels) < 3 or len(columns) < 3:
            continue
        levels = sorted(levels)
        for bottom, top in zip(levels, levels[1:]):
            xs = tuple(sorted(x for x, spans in columns if covers(spans, bottom, top)))
            if len(xs) < 3 or xs[0] != left or xs[-1] != right:
                yield None
            else:
                yield xs, bottom, top
        yield None


def page_blocks(page):
    runs, path, edges = [], [], []
    start = None

    def text_run(value, cm, tm, font, size):
        if value.strip():
            x, y = point(cm, tm[4], tm[5])
            bold = "bold" in str((font or {}).get("/BaseFont", "")).casefold()
            mono = bool(re.search(r"mono|courier|consolas", str((font or {}).get("/BaseFont", "")), re.I))
            runs.append((x, y, value, size, bold, mono))

    def drawing(op, args, cm, _tm):
        nonlocal start
        if op == b"m":
            start = point(cm, *args)
        elif op == b"l" and start is not None:
            end = point(cm, *args)
            path.append((start, end))
            start = end
        elif op == b"re":
            x, y, w, h = args
            corners = [point(cm, a, b) for a, b in ((x, y), (x + w, y), (x + w, y + h), (x, y + h))]
            path.extend(zip(corners, corners[1:] + corners[:1]))
        elif op in {b"S", b"s", b"B", b"B*", b"b", b"b*"}:
            edges.extend(path)
            path.clear()
            start = None
        elif op in {b"n", b"f", b"F", b"f*"}:
            path.clear()
            start = None

    plain = page.extract_text(visitor_text=text_run, visitor_operand_before=drawing)
    if not runs:
        return [("plain", plain.strip(), None, None)]

    horizontal_edges, vertical = defaultdict(set), defaultdict(set)
    for (x1, y1), (x2, y2) in edges:
        if y1 == y2 and abs(x1 - x2) > 1:
            horizontal_edges[y1].add(tuple(sorted((x1, x2))))
        if x1 == x2 and abs(y1 - y2) > 1:
            vertical[x1].add(tuple(sorted((y1, y2))))

    horizontal = defaultdict(set)
    for y, spans in horizontal_edges.items():
        left, right = sorted(spans)[0]
        for start, end in sorted(spans)[1:]:
            if start <= right + 0.2:
                right = max(right, end)
            else:
                horizontal[left, right].add(y)
                left, right = start, end
        horizontal[left, right].add(y)

    # Keep adjacent rows with the same ruled columns together, including split vertical rules.
    grids = []
    previous = None
    for row in table_grids(horizontal, vertical):
        if row and previous and previous[0] == row[0] and previous[2] == row[1]:
            grids[-1][1].append(row[2])
        elif row:
            grids.append((row[0], [row[1], row[2]]))
        previous = row

    tables, used = [], set()
    for xs, ys in grids:
        if len(ys) < 3:
            continue
        cells = [[[] for _ in xs[1:]] for _ in ys[1:]]
        members = set()
        for index, (x, y, value, *_rest) in enumerate(runs):
            if index not in used and xs[0] <= x < xs[-1] and ys[0] <= y < ys[-1]:
                cells[bisect_right(ys, y) - 1][bisect_right(xs, x) - 1].append((x, y, value))
                members.add(index)
        rows = [
            [prose(" ".join(run[2].strip() for run in sorted(cell, key=lambda run: (-run[1], run[0]))))
             for cell in row] for row in reversed(cells)
        ]
        if sum(bool(cell) for cell in rows[0]) >= 2 and any(any(row) for row in rows[1:]):
            boxes = [
                [[left, bottom, right, top] for left, right in zip(xs, xs[1:])]
                for bottom, top in reversed(list(zip(ys, ys[1:])))
            ]
            tables.append((ys[-1], "table", rows, boxes))
            used.update(members)

    lines = defaultdict(list)
    for index, (x, y, value, size, bold, mono) in enumerate(runs):
        if index not in used:
            lines[y].append((x, index, value, size, bold, mono))
    ambiguous = not tables and len(horizontal_edges) >= 3 and len(vertical) >= 3
    baselines = sorted(lines, reverse=True)
    start = 0
    while start < len(baselines):
        y = baselines[start]
        header = sorted(lines[y])
        columns = [round(run[0], 0) for run in header]
        if len(columns) < 2 or any(b - a < 32 for a, b in zip(columns, columns[1:])) or not all(run[4] for run in header):
            start += 1
            continue
        end = start + 1
        while end < len(baselines):
            following = sorted(lines[baselines[end]])
            if ([round(run[0], 0) for run in following] != columns
                    or baselines[end - 1] - baselines[end] > 2.5 * max(run[3] for run in following)):
                break
            end += 1
        if end - start < 3:
            ambiguous |= end > start + 1
            start += 1
            continue
        rows = [[prose(run[2]) for run in sorted(lines.pop(row))] for row in baselines[start:end]]
        tables.append((y, "table", rows, [[None] * len(columns) for _ in rows]))
        start = end
    blocks = tables
    margin = float(page.mediabox.bottom) + float(page.mediabox.height) * 0.05
    for y, line in lines.items():
        line.sort()
        # Same-position callbacks can be parts of one styled line. Separate distinct text columns.
        parts = []
        last_x = line[0][0]
        for x, _, value, *_ in line:
            if parts and x - last_x > 36:
                parts.append("  ")
            parts.append(value.rstrip("\n"))
            last_x = x
        code = all(run[5] for run in line)
        value = normalize_text("".join(parts)).rstrip() if code else prose("".join(parts))
        size = max(run[3] for run in line)
        level = 0
        if not code and all(run[4] for run in line) and size >= 11:
            level = 1 if size >= 18 else 2
        kind = "margin" if y < margin else "code" if code else "line"
        blocks.append((y, kind, value, (size, level)))

    result = []
    previous = None
    for y, kind, value, style in sorted(blocks, key=lambda block: -block[0]):
        if kind in {"table", "margin"}:
            result.append((kind, value, None, style if kind == "table" else None))
            previous = None
            continue
        size, level = style
        continuation = not level or (level == 1 and not re.match(r"\d+[.)] ", value))
        if previous and previous[1:] == (level, kind) and continuation and y >= previous[0] - size * 1.6:
            result[-1][1].append(value)
        else:
            result.append((kind, [value], level, None))
        previous = (y, level, kind)
    normalized = [(kind, (" " if level else "\n").join(value) if kind in {"line", "code"} else value, level, boxes)
                  for kind, value, level, boxes in result]
    if ambiguous:
        normalized.append(("diagnostic", "PDF_TABLE_AMBIGUOUS", None, None))
    return normalized


def render_pages(pages):
    def running_footer(value):
        return re.sub(r"(?i)\b(page|trang)\s+\d+\s*$", r"\1 #", value)

    margins = Counter(signature for page in pages for signature in {
        running_footer(value) for kind, value, _, _ in page if kind == "margin"
    })
    blocks = []
    diagnostics = {}
    for page_number, page in enumerate(pages, 1):
        for index, (kind, value, level, boxes) in enumerate(page):
            if kind == "diagnostic":
                diagnostics[page_number] = value
                continue
            if kind == "margin" and margins[running_footer(value)] > 1:
                continue
            if kind == "table":
                rows = [(page_number, row, row_boxes) for row, row_boxes in zip(value, boxes)]
                if index == 0 and blocks and blocks[-1][0] == "table" and blocks[-1][1][0][1] == value[0]:
                    blocks[-1][1].extend(rows[1:])
                else:
                    blocks.append((kind, rows, level, page_number))
            else:
                blocks.append((kind, value, level, page_number))

    parts, locations = [], []
    offset = 0

    def append(text, page=None, box=None):
        nonlocal offset
        if text and page:
            warning = diagnostics.pop(page, None)
            locations.append({"start": offset, "end": offset + len(text), "page": page,
                              **({"box": box} if box else {}), **({"warning": warning} if warning else {})})
        parts.append(text)
        offset += len(text)

    for kind, value, level, page in blocks:
        if not value:
            continue
        if parts:
            append("\n\n")
        if kind == "table":
            for i, (row_page, cells, boxes) in enumerate(value):
                if i:
                    append("\n")
                append("| ")
                for cell, box in zip(cells, boxes):
                    append(cell.replace("\\", "\\\\").replace("|", "\\|"), row_page, box)
                    append(" | ")
                # Avoid a generated trailing space on each Markdown row.
                parts[-1] = " |"
                offset -= 1
                if i == 0:
                    append("\n|" + " --- |" * len(cells))
        else:
            if kind == "code":
                append("```\n")
            elif level:
                append(f"{'#' * level} ")
            append(normalize_text(value), page)
            if kind == "code":
                append("\n```")
    return {"text": "".join(parts), "locations": locations}


def parse(path):
    with Path(path).open("rb") as file:
        reader = PdfReader(file)
        if reader.is_encrypted:
            raise PermissionError
        if len(reader.pages) > DEFAULTS["ingestion"]["maxParsePages"]:
            raise ValueError
        size, pages = 0, []
        for page in reader.pages:
            blocks = page_blocks(page)
            size += len(render_pages([blocks])["text"])
            if size > DEFAULTS["ingestion"]["maxInlineTextCodePoints"]:
                raise ValueError
            pages.append(blocks)
    return render_pages(pages)


if __name__ == "__main__":
    try:
        Path(sys.argv[2]).write_text(compact(parse(sys.argv[1])), encoding="utf-8")
    except PermissionError:
        sys.exit(2)
    except Exception:
        sys.exit(1)
