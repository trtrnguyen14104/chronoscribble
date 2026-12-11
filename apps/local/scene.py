import base64
import math
import re
import unicodedata
from functools import lru_cache
from html import escape
from io import BytesIO

from PIL import Image, ImageDraw, ImageFont

from .contracts import DEFAULTS, read_contract, renderer_font, require

METADATA = read_contract("render-v1.json")
FONT_VERSION = METADATA["fontVersion"]
TEMPLATE_VERSION = METADATA["templateVersion"]
SUBSETS = ("latin", "latin-ext", "vietnamese")
REVIEWS = {
    "vi": {"accepted": "Đã duyệt", "pending": "Chờ duyệt", "rejected": "Đã từ chối"},
    "en": {"accepted": "Reviewed", "pending": "Pending review", "rejected": "Rejected"},
}


@lru_cache(maxsize=128)
def font(subset, size):
    return ImageFont.truetype(str(renderer_font(f"fonts/{subset}-400.woff2")), size)


@lru_cache(maxsize=4096)
def font_subset(char):
    for subset in SUBSETS:
        item = font(subset, 16)
        if tuple(item.getmask(char)) != tuple(item.getmask("\uffff")):
            return subset
    return "latin"


def text_runs(text):
    run, prev = "", None
    for char in text:
        subset = font_subset(char)
        if run and subset != prev:
            yield run, prev
            run = ""
        run, prev = run + char, subset
    if run:
        yield run, prev


def measure(text, size):
    return sum(font(subset, size).getlength(run) for run, subset in text_runs(text))


def wrap(text, width, size=14):
    result = []
    for paragraph in unicodedata.normalize("NFC", text).split("\n"):
        line = ""
        for word in re.split(r"\s+", paragraph):
            if line and measure(f"{line} {word}", size) > width:
                result.append(line)
                line = ""
            for char in word:
                if line and measure(line + char, size) > width:
                    result.append(line)
                    line = ""
                line += char
            line += " "
        result.append(line.rstrip())
    return result


def node_height(node):
    width = node["width"] - 32
    return 52 + len(wrap(node["label"], width, 16)) * 24 + len(wrap(node.get("summary", ""), width)) * 21


def overlaps(a, b, gap):
    return (a["x"] < b["x"] + b["width"] + gap and a["x"] + a["width"] + gap > b["x"]
            and a["y"] < b["y"] + b["height"] + gap and a["y"] + a["height"] + gap > b["y"])


def layout(scene):
    placed = [node for node in scene["nodes"] if node["pinned"]]
    require(all(not overlaps(a, b, 0) for index, a in enumerate(placed) for b in placed[:index]), 422,
            "DIAGRAM_PIN_COLLISION", "Pinned nodes overlap. Move or unpin one of them, then arrange the diagram again.")
    y = 40
    for node in scene["nodes"]:
        if node["pinned"]:
            continue
        node.update({"width": 300, "x": 40, "y": y})
        node["height"] = node_height(node)
        while any(overlaps(node, other, 30) for other in placed):
            node["x"] += 360
            if node["x"] > 1120:
                node["x"] = 40
                node["y"] += node["height"] + 70
        placed.append(node)
        if scene["template"] == "process":
            y = node["y"] + node["height"] + 70
    for edge in scene["edges"]:
        edge["waypoints"] = []
    return scene


def edge_geometry(nodes, edge, language):
    source, target = nodes.get(edge["fromNodeId"]), nodes.get(edge["toNodeId"])
    require(source and target, 422, "INVALID_SCENE", "An edge endpoint is missing.")
    origin = edge.get("originSnapshot")
    review = edge.get("reviewStatusSnapshot")
    qualifiers = []
    if origin == "inferred":
        qualifiers.append("Suy luận" if language == "vi" else "Inferred")
    elif origin == "mixed":
        qualifiers.append("Nhiều loại nguồn" if language == "vi" else "Mixed origins")
    if review in ("pending", "rejected"):
        qualifiers.append(REVIEWS[language][review])
    label = edge["label"] + ("\n[" + " · ".join(qualifiers) + "]" if qualifiers else "")
    lines = wrap(label, 220)
    height = len(lines) * 21 + 10
    x1, x2 = source["x"] + source["width"] / 2, target["x"] + target["width"] / 2
    y1, y2 = source["y"], target["y"]
    if abs(source["x"] - target["x"]) > abs(y1 - y2):
        lane = min(y1, y2) - 45
        tx, ty = (x1 + x2) / 2 - 110, lane - height - 6
    else:
        if y2 > y1:
            y1 += source["height"]
        else:
            y2 += target["height"]
        lane = (y1 + y2) / 2
        tx, ty = (x1 + x2) / 2 + 12, lane - height / 2
    points = [(x1, y1), (x1, lane), (x2, lane), (x2, y2)]
    if edge["waypoints"]:
        points = [points[0], *((point["x"], point["y"]) for point in edge["waypoints"]), points[-1]]
    return points, tx, ty, lines, height


class Drawing:
    def __init__(self, bounds, scale, raster):
        self.x, self.y, self.width, self.height = bounds
        self.scale = scale
        self.parts = []
        self.image = Image.new("RGBA", (math.ceil(self.width * scale), math.ceil(self.height * scale))) if raster else None
        self.draw = ImageDraw.Draw(self.image) if self.image else None

    def position(self, x, y):
        return (x - self.x) * self.scale, (y - self.y) * self.scale

    def rectangle(self, x, y, w, h, fill, border=None):
        border = border or fill
        if self.draw:
            self.draw.rounded_rectangle([self.position(x, y), self.position(x + w, y + h)],
                                        radius=8 * self.scale, fill=fill, outline=border)
        else:
            self.parts.append(f'<rect x="{x}" y="{y}" width="{w}" height="{h}" rx="8" fill="{fill}" stroke="{border}"/>')

    def line(self, points, close=False):
        color = "#74628c"
        if self.draw:
            coordinates = [self.position(x, y) for x, y in points]
            if close:
                self.draw.polygon(coordinates, fill=color)
            else:
                self.draw.line(coordinates, fill=color, width=max(1, round(2 * self.scale)))
        else:
            coordinates = " ".join(f"{x},{y}" for x, y in points)
            if close:
                self.parts.append(f'<polygon points="{coordinates}" fill="{color}"/>')
            else:
                self.parts.append(f'<polyline points="{coordinates}" fill="none" stroke="{color}" stroke-width="2"/>')

    def text(self, value, x, y, size=14, fill="#292436"):
        if self.draw:
            x, y = self.position(x, y)
            for run, subset in text_runs(value):
                selected = font(subset, max(1, round(size * self.scale)))
                self.draw.text((x, y), run, font=selected, fill=fill, anchor="ls")
                x += selected.getlength(run)
        else:
            self.parts.append(f'<text x="{x}" y="{y}" font-size="{size}" fill="{fill}">{escape(value)}</text>')

    def result(self):
        if self.image:
            output = BytesIO()
            self.image.save(output, format="PNG")
            return output.getvalue()
        fonts = "".join(
            '@font-face{font-family:Chronoscribble;src:url(data:font/woff2;base64,'
            + base64.b64encode(renderer_font(f"fonts/{subset}-400.woff2").read_bytes()).decode()
            + ") format('woff2');}" for subset in SUBSETS
        )
        return (f'<svg xmlns="http://www.w3.org/2000/svg" width="{self.width * self.scale}" height="{self.height * self.scale}"'
                f' viewBox="{self.x} {self.y} {self.width} {self.height}"><style>{fonts}text{{font-family:Chronoscribble,sans-serif}}</style>'
                + "".join(self.parts) + "</svg>").encode()


def render(scene, format_name, scale=1, background="white"):
    require(scene["fontVersion"] == FONT_VERSION and scene["templateVersion"] == TEMPLATE_VERSION,
            422, "RENDERER_UNAVAILABLE", "This scene requires another frozen font or template version.")
    lang = scene["displayLang"]
    nodes = {node["id"]: node for node in scene["nodes"]}
    routes = [edge_geometry(nodes, edge, lang) for edge in scene["edges"]]
    points = [(0, 0), (300, 150)]
    for node in scene["nodes"]:
        points.extend([(node["x"], node["y"]), (node["x"] + node["width"], node["y"] + node["height"])])
    for route, tx, ty, _, height in routes:
        points.extend([*route, (tx - 5, ty - 5), (tx + 225, ty + height + 5)])
    x_values, y_values = zip(*points)
    left, top = min(x_values) - 30, min(y_values) - 30
    width, height = math.ceil(max(x_values) - left + 30), math.ceil(max(y_values) - top + 30)
    require(math.ceil(width * scale) * math.ceil(height * scale) <= DEFAULTS["diagram"]["maxPngPixels"]
            and width * scale <= 16384 and height * scale <= 16384, 422,
            "EXPORT_TOO_LARGE", "Reduce the scene bounds or export scale.")
    drawing = Drawing((left, top, width, height), scale, format_name == "png")
    if background == "white":
        drawing.rectangle(left, top, width, height, "#ffffff")
    for edge, (route, x, y, lines, label_height) in zip(scene["edges"], routes):
        drawing.line(route)
        if edge.get("typeSnapshot") != "alternative":
            end_x, end_y = route[-1]
            px, py = route[-2]
            angle = math.atan2(end_y - py, end_x - px)
            arrow = [(end_x, end_y), *((end_x - 12 * math.cos(angle + side), end_y - 12 * math.sin(angle + side))
                                       for side in (-.4, .4))]
            drawing.line(arrow, close=True)
        drawing.rectangle(x - 5, y - 5, 230, label_height, "#ffffff")
        for index, line in enumerate(lines):
            drawing.text(line, x, y + 16 + 21 * index)
    for node in scene["nodes"]:
        x, y, w, h = (node[name] for name in ("x", "y", "width", "height"))
        require(w >= 80 and h >= node_height(node), 422, "TEXT_CLIPPED",
                "Increase node height or width to fit the frozen text.")
        drawing.rectangle(x, y, w, h, "#faf8fd", "#aa9cbd")
        line_y = y + 30
        for line in wrap(node["label"], w - 32, 16):
            drawing.text(line, x + 16, line_y, 16)
            line_y += 24
        line_y += 8
        for line in wrap(node.get("summary", ""), w - 32):
            drawing.text(line, x + 16, line_y)
            line_y += 21
        explained = node.get("contentStatusSnapshot") == "explained"
        label = ("Có giải thích" if explained else "Chỉ nhắc tên") if lang == "vi" else ("Explained" if explained else "Mentioned only")
        review = REVIEWS[lang].get(node.get("reviewStatusSnapshot"), "")
        drawing.text(f"{label} · {review}", x + 16, y + h - 12, 11, "#665878")
    return drawing.result()
