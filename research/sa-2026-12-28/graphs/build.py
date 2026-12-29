"""Generate the three argument maps from the reviewed HoldsUp reports.

From the project root: uv run --frozen --with reportlab python research/sa-2026-12-28/graphs/build.py
Only the placement and short labels are editorial. Every edge and state comes from HoldsUp.
"""

from __future__ import annotations

import math
import re
import runpy
from collections import Counter
from dataclasses import dataclass
from itertools import combinations, pairwise
from pathlib import Path

from reportlab.lib.colors import HexColor
from reportlab.lib.pagesizes import A3, A4
from reportlab.pdfbase.pdfmetrics import stringWidth
from reportlab.pdfgen.canvas import Canvas

from holdsup import Analyzer, render_dot

HERE = Path(__file__).resolve().parent
PDF = HERE.parents[2] / "output/pdf/situational-awareness-argument-maps.pdf"
BASE = HERE.parents[2] / "examples/situational-awareness"
DATE = "2026-12-28"
W, H = 1200, 1697
INK = "#132e3d"
QUIET = "#4b6271"
MUTED = "#697d85"
PAPER = "#fcfbf7"
GREEN = "#006656"
LIVE = "#108370"
LIVE_BG = "#e1f3eb"
BLUE = "#234a8c"
AMBER = "#925211"
RED = "#ae3927"
CORAL = "#c54c38"
RED_BG = "#fef0eb"
RULE = "#cfdbdb"
WHITE = "#ffffff"
PALE = "#eef2f3"


def reports():
    data = runpy.run_path(str(HERE.parent / "replay.py"))
    read = data["read"]
    inputs = data["checked_inputs"](read(HERE.parent / "extension.json"))
    engine = Analyzer(*inputs, options={"require_bound": True}, as_of=DATE)
    timeline = engine.evaluate(explore=False)
    if timeline.context.input_revision != read(HERE.parent / "results.json")["input_revision"]:
        raise ValueError("Review the timeline before regenerating the maps.")
    yield "timeline", timeline
    for name in ("power", "institutions"):
        yield (
            name,
            Analyzer(
                read(BASE / f"{name}.json"), read(BASE / f"{name}.review.json"), as_of=DATE
            ).evaluate(explore=False),
        )


def topology(r):
    """Use inference vertices, preserving conjunctions and the targets of undercuts."""
    for name, step in r.steps.items():
        for premise in step.inputs:
            yield premise, name, r.claims[premise].label == "in", False
        yield name, step.conclusion, step.label == "in", False
    for obj in r.objections.values():
        if obj.via:
            raise ValueError("Add a separate applicability vertex to this layout.")
        yield obj.by, obj.target, obj.status == "active", True


@dataclass
class Node:
    key: str
    x: float
    y: float
    w: float
    h: float
    lines: list[str]
    step: bool

    def port(self, tag):
        side, offset = tag[0], float(tag[1:] or 0)
        if side in "bt":
            if abs(offset) > self.w / 2 - 11:
                raise ValueError((self.key, tag))
            return (self.x + offset, self.y + (1 if side == "b" else -1) * self.h / 2)
        if abs(offset) > self.h / 2 - 5:
            raise ValueError((self.key, tag))
        return (self.x + (1 if side == "r" else -1) * self.w / 2, self.y + offset)


def advance(start, toward, amount):
    dist = math.dist(start, toward)
    return tuple(a + (b - a) * amount / dist for a, b in zip(start, toward, strict=True))


class Sheet:
    def __init__(self, c, report, number, name):
        self.c = c
        self.r = report
        self.number = number
        self.name = name
        self.nodes = {}
        self.edges = {}
        self.small = number > 1
        size = A4 if self.small else A3
        c.setPageSize(size)
        c.scale(*[v / base for v, base in zip(size, [W, H], strict=True)])
        c.bookmarkPage(name)
        c.addOutlineEntry(
            ["Two routes to superintelligence", "Electricity use", "Federal involvement"][
                number - 1
            ],
            name,
        )
        self.rect(0, 0, W, H, PAPER)
        c.setLineJoin(1)
        c.setLineCap(1)

    def rect(self, x, y, w, h, fill, stroke=None, rad=0, pen=1):
        c = self.c
        c.setFillColor(HexColor(fill))
        if stroke:
            c.setLineWidth(pen)
            c.setStrokeColor(HexColor(stroke))
        c.roundRect(x, H - y - h, w, h, rad, stroke=bool(stroke), fill=1)

    def line(self, x, y, u, v, col=RULE, pen=1.3):
        c = self.c
        c.setLineWidth(pen)
        c.setStrokeColor(HexColor(col))
        c.line(x, H - y, u, H - v)

    def text(self, x, y, t, size=15, col=INK, font="Helvetica", align="left", width=None):
        c = self.c
        w = stringWidth(t, font, size)
        if width and w > width + 0.5:
            raise ValueError(f"Text too wide ({w:.1f} > {width:.1f}): {t}")
        if align == "center":
            x -= w / 2
        elif align == "right":
            x -= w
        if x < 0 or x + w > W or y > H:
            raise ValueError((x, y, w, t))
        c.setFillColor(HexColor(col))
        c.setFont(font, size)
        c.drawString(x, H - y, t)

    def section(self, x, y, caption, right, col=BLUE):
        font = "Helvetica-Bold"
        size = 15.5 if self.small else 12.5
        w = stringWidth(caption, font, size)
        self.text(x, y, caption, size, col, font, width=right - x)
        if right - x - w > 30:
            self.line(x + w + 12, y - size * 0.3, right, y - size * 0.3, RULE, 1.25)

    def heading(self, title, subtitle):
        r = self.r
        f = 16 if self.small else 14
        self.text(42, 41, "HOLDSUP    /    SITUATIONAL AWARENESS", f, BLUE, "Helvetica-Bold")
        summary = f"{len(r.claims)} claims    /    {len(r.steps)} inferences    /    {len(r.objections)} objections"
        self.text(1158, 41, summary, f, QUIET, "Helvetica", align="right")
        self.text(
            40,
            90 if self.small else 86,
            title,
            46 if self.small else 41,
            INK,
            "Times-Bold",
            width=1115,
        )
        self.text(
            42,
            126 if self.small else 113,
            subtitle,
            21 if self.small else 17,
            QUIET,
            width=1115,
        )
        self.line(42, 152 if self.small else 133, 1158, 152 if self.small else 133)
        y = 190 if self.small else 162
        swatches = [
            ("Supported", LIVE_BG, LIVE),
            ("Unsupported", WHITE, MUTED),
            ("Inference", PALE, QUIET),
            ("Contradicted", RED_BG, RED),
        ]
        if self.number == 2:
            swatches[1] = ("Blocked step", PALE, MUTED)
            swatches[2] = ("Proved step", LIVE_BG, LIVE)
        if self.number == 3:
            swatches[-1] = ("Open inference", "#fff4e2", "#b77732")
        for i, (key, bg, stroke) in enumerate(swatches[: 4 if self.small else 3]):
            x = (45, 290, 560, 823)[i] if self.small else (44, 212, 387)[i]
            self.rect(
                x,
                y - 14,
                34 if self.small else 29,
                19,
                bg,
                stroke,
                10
                if key in {"Blocked step", "Proved step", "Open inference", "Inference"}
                else 3,
                1.5,
            )
            self.text(x + (47 if self.small else 39), y, key, 19 if self.small else 15, INK)
        if not self.small:
            self.arrow([(556, y - 5), (600, y - 5)], False, False)
            self.text(608, y, "Proposed link", 15)
            self.arrow([(749, y - 5), (791, y - 5)], True, True)
            self.text(799, y, "Active objection", 15)
            self.arrow([(959, y - 5), (1003, y - 5)], False, True)
            self.text(1011, y, "Possible objection", 15)

    def footer(self, caption):
        self.line(42, 1625, 1158, 1625)
        size = 16 if self.small else 13.5
        self.text(42, 1655, caption, size, QUIET, width=956)
        self.text(
            1158, 1655, f"0{self.number}   /   03", size, INK, "Helvetica-Bold", align="right"
        )

    def node(self, key, x, y, width, label):
        if key in self.nodes:
            raise ValueError(key)
        lines = label.split("|")
        step = key in self.r.steps
        if not step and key not in self.r.claims:
            raise ValueError(f"Unknown node {key}")
        if self.small:
            h = (70 if step else 81) + 26 * (len(lines) - 1)
        else:
            h = (45 if step else 51) + 18 * (len(lines) - 1)
        self.nodes[key] = Node(key, x, y, width, h, lines, step)

    def wire(self, source, target, start="b", end="t", *via):
        if (source, target) in self.edges:
            raise ValueError(f"Duplicate route {source} to {target}")
        self.edges[source, target] = (start, end, via)

    def arrow(self, points, live, objection):
        c = self.c
        k = 1.35 if self.small else 1
        color = (RED if live else CORAL) if objection else (LIVE if live else MUTED)
        path = c.beginPath()
        path.moveTo(points[0][0], H - points[0][1])
        for a, b, z in zip(points, points[1:], points[2:], strict=False):
            radius = min(9 * k, math.dist(a, b) * 0.43, math.dist(b, z) * 0.43)
            x, y = advance(b, a, radius)
            u, v = advance(b, z, radius)
            path.lineTo(x, H - y)
            path.curveTo(b[0], H - b[1], b[0], H - b[1], u, H - v)
        x, y = points[-1]
        path.lineTo(x, H - y)
        c.saveState()
        c.setLineWidth(6.5 * k)
        c.setStrokeColor(HexColor(PAPER))
        c.drawPath(path)
        pen = 2.25 if objection else 1.9 if live else 1.55
        c.setLineWidth(pen * k)
        c.setStrokeColor(HexColor(color))
        if not live:
            c.setDash(4 * k, 4 * k)
        c.drawPath(path)
        c.restoreState()
        left, top = advance(points[-1], points[-2], 1)
        dx, dy = left - x, top - y
        # T-shaped objections have a perpendicular end. Arrows point along the last leg.
        if objection:
            self.line(
                x - 7 * k * dy, y + 7 * k * dx, x + 7 * k * dy, y - 7 * k * dx, color, 2.8 * k
            )
        else:
            for sign in (-1, 1):
                self.line(
                    x,
                    y,
                    x + 7 * k * dx + sign * 4 * k * dy,
                    y + 7 * k * dy - sign * 4 * k * dx,
                    color,
                    pen * k,
                )

    def paint(self, n):
        r = self.r
        is_target = n.key == r.thesis
        obj = (r.steps if n.step else r.claims)[n.key]
        live = obj.label == "in"
        tag = obj.status.upper()
        if n.step:
            if obj.local == "rejected":
                tag = "REJECTED"
            elif live and obj.local == "entailed":
                tag = "PROVED"
            elif live and obj.local == "approved":
                tag = "APPROVED"
            if len(obj.inputs) > 1:
                tag += (
                    "   /   BOTH" if len(obj.inputs) == 2 else f"   /   ALL {len(obj.inputs)}"
                )
        elif n.key in self.challenges:
            tag = "OBJECTION" if live else "HYPOTHETICAL"
        elif len(obj.incoming_steps) > 1:
            tag += "   /   EITHER"
        bg, stroke, fg = (LIVE_BG, LIVE, GREEN) if live else (WHITE, "#9cacb4", QUIET)
        if n.step and not live:
            bg = PALE
            stroke = MUTED
            if obj.status == "open":
                bg, stroke, fg = "#fff4e2", "#b77732", AMBER
        if (
            n.key in self.challenges
            or obj.status in ("contradicted", "defeated")
            or tag.startswith("REJECTED")
        ):
            bg, stroke, fg = RED_BG, CORAL, RED
        if is_target:
            bg, stroke, fg = (GREEN, GREEN, WHITE) if live else (INK, INK, WHITE)
        c = self.c
        c.saveState()
        if n.key in self.challenges and not live:
            c.setDash(5, 4)
        self.rect(
            n.x - n.w / 2, n.y - n.h / 2, n.w, n.h, bg, stroke, n.h / 2 if n.step else 9, 1.5
        )
        c.restoreState()
        size = (20 if n.step else 23) if self.small else (13.5 if n.step else 15)
        caption = 15 if self.small else 10.5
        top = n.y - n.h / 2
        self.text(
            n.x,
            top + (24 if self.small else 16),
            tag,
            caption,
            fg,
            "Helvetica-Bold",
            "center",
            n.w - 18,
        )
        y = top + (51 if n.step else 56) if self.small else top + (33 if n.step else 36)
        for i, t in enumerate(n.lines):
            self.text(
                n.x,
                y + i * (26 if self.small else 18),
                t,
                size,
                WHITE if is_target else INK,
                "Helvetica-Bold" if is_target or n.step else "Helvetica",
                "center",
                n.w - 18,
            )

    def finish(self):
        r = self.r
        if self.nodes.keys() != r.claims.keys() | r.steps.keys():
            raise ValueError(self.nodes.keys() ^ (r.claims.keys() | r.steps.keys()))
        for n, m in combinations(self.nodes.values(), 2):
            if abs(n.x - m.x) < (n.w + m.w) / 2 + 8 and abs(n.y - m.y) < (n.h + m.h) / 2 + 8:
                raise ValueError(f"Not enough clearance: {n.key}, {m.key}")
        edges = list(topology(r))
        if len(edges) != len(self.edges) or self.edges.keys() != {
            (a, b) for a, b, _, _ in edges
        }:
            raise ValueError(self.edges.keys() ^ {(a, b) for a, b, _, _ in edges})
        self.challenges = {a for a, _, _, attack in edges if attack}
        for a, b, live, attack in edges:
            start, end, via = self.edges[a, b]
            points = [self.nodes[a].port(start), *via, self.nodes[b].port(end)]
            points[0] = advance(points[0], points[1], 3)
            points[-1] = advance(points[-1], points[-2], 5)
            for u, v in pairwise(points):
                steps = math.ceil(math.dist(u, v))
                for index in range(1, steps):
                    x, y = advance(u, v, index)
                    for node in self.nodes.values():
                        if (
                            node.key not in (a, b)
                            and abs(node.x - x) < node.w / 2 + 4
                            and abs(node.y - y) < node.h / 2 + 4
                        ):
                            raise ValueError(f"{a} to {b} runs into {node.key}")
            self.arrow(points, live, attack)
        for n in self.nodes.values():
            self.paint(n)
        self.c.showPage()


def timeline(p):
    p.heading(
        "Two routes to superintelligence by 2030",
        "Scaling is a projection. Both timelines depend on turning parallel work into a tenfold increase in research speed.",
    )
    p.section(44, 204, "SCALING THROUGH 2027", 667)
    p.section(692, 204, "LATER EVIDENCE   /   2026", 1158)
    p.section(44, 586, "DIRECT ROUTE   /   2027", 272)
    p.section(665, 586, "CODING EVIDENCE", 844)
    p.text(1017, 586, "STAGED   /   2027-28", 12.5, BLUE, "Helvetica-Bold", "center", width=154)
    n = p.node
    n("hardware_band", 116, 256, 150, "Physical compute|100-1,000 times")
    n("algorithm_band", 277, 256, 148, "Algorithm gains|10-1,000 times")
    n("add_bands", 196, 337, 181, "Add exponents")
    n("envelope", 196, 418, 213, "Effective compute|1,000-1,000,000 times")
    n("compute_record", 438, 256, 148, "Past growth in|training compute")
    n("efficiency_record", 599, 256, 148, "Past gains on|language tests")
    n("sustain", 450, 418, 192, "Extend both trends")
    n("growth", 450, 508, 233, "Both gains compound|on the same workload")
    n("data_wall", 170, 508, 223, "A shortage of training|data stops scaling")
    n("supervised", 760, 256, 148, "Supervised|research work")
    n("experiments", 921, 256, 148, "More experiments|per researcher")
    n("pace", 1082, 256, 150, "Faster gains on|benchmarks")
    n("read_across", 970, 337, 223, "Infer overall productivity")
    n("tool_record", 672, 418, 167, "Early success|using tools")
    n("start", 869, 418, 176, "Infer early gains")
    n("early", 1031, 508, 209, "Engineering work|speeds up 1.5-2 times")
    n("exam_record", 119, 650, 158, "GPT-4 exam|performance")
    n("transfer", 309, 650, 169, "Infer judgment")
    n("autonomy", 522, 650, 180, "Infer autonomy")
    n("tasks", 751, 650, 198, "Strong coding and|optimization results")
    n("expand", 1011, 650, 226, "Extend to harder tasks")
    n("expert", 309, 744, 188, "Expert research|judgment")
    n("agent", 522, 744, 196, "Independent work|over weeks")
    n("proxy", 751, 744, 195, "Use coding as proxy")
    n("gap", 648, 834, 163, "Weaker judgment|with slow feedback")
    n("oversight_gap", 832, 834, 177, "No fully autonomous|workflow in the index")
    n("substitution", 330, 834, 238, "Combine both abilities")
    n("agi_2027", 330, 926, 271, "Full research role plausible|by the end of 2027")
    n("ahead", 330, 1014, 231, "Meet the later deadline")
    n("near", 1011, 744, 205, "More than 90% of|research automated")
    n("triple", 1035, 834, 174, "Infer speedup")
    n("three", 1035, 926, 177, "Research progress|at least triples")
    n("finish", 1011, 1014, 238, "Automate the last tasks")
    n("ready", 506, 1096, 290, "Full automation plausible in time|for the 2028-29 acceleration")
    p.section(44, 1167, "SHARED ROUTE   /   DEPLOYMENT AND DISCOVERY", 469)
    p.section(662, 1113, "COMPUTE BUDGET   /   SCENARIO INPUTS", 1158)
    n("tokens", 706, 1175, 170, "1 trillion tokens|per hour")
    n("reserve", 893, 1175, 170, "Half reserved|for experiments")
    n("price", 1079, 1175, 170, "6,000 tokens per|worker-hour")
    n("count_slots", 906, 1266, 209, "Divide available tokens")
    n("slots", 906, 1350, 260, "83.3 million simultaneous|token streams")
    n("deploy", 506, 1266, 232, "Deploy productive copies")
    n("fleet", 506, 1350, 256, "Millions of productive|AI researchers")
    n("compress", 506, 1438, 238, "Accelerate research")
    n(
        "serial_limit",
        893,
        1438,
        303,
        "More than 10% of the critical path|remains sequential at its old speed",
    )
    n("fast", 506, 1533, 237, "A decade of advances|in one year")
    n("leap", 765, 1533, 209, "Generalize the gains")
    n("super_2030", 1037, 1533, 248, "Superintelligence|by 2030")
    e = p.wire
    e("hardware_band", "add_bands", "b", "t-46")
    e("algorithm_band", "add_bands", "b", "t46")
    e("add_bands", "envelope")
    e("envelope", "sustain", "r", "l")
    e("compute_record", "sustain", "b", "t-32", (438, 341), (418, 341))
    e("efficiency_record", "sustain", "b", "t50", (599, 348), (500, 348))
    e("data_wall", "sustain", "r", "b-58", (300, 508), (300, 458), (392, 458))
    e("sustain", "growth")
    e("supervised", "read_across", "b", "t-70", (760, 302), (900, 302))
    e("experiments", "read_across", "b", "t-21")
    e("pace", "read_across", "b", "t72")
    e("read_across", "early", "b61", "t")
    e("tool_record", "start", "r", "l")
    e("start", "early", "b", "l", (869, 508))
    e("growth", "transfer", "b-65", "t", (385, 564), (309, 564))
    e("exam_record", "transfer", "r", "l")
    e("growth", "autonomy", "b30", "t-38")
    e("growth", "expand", "b84", "t-78", (534, 565), (933, 565))
    e("tool_record", "autonomy", "b-68", "t42", (604, 598), (564, 598))
    e("early", "expand", "b70", "t90")
    e("expand", "near")
    e("transfer", "expert")
    e("autonomy", "agent")
    e("tasks", "proxy")
    e("proxy", "agent", "l", "r")
    e("gap", "proxy", "t31", "b-72")
    e("oversight_gap", "proxy", "t-9", "b72")
    e("expert", "substitution", "b", "t-48")
    e("agent", "substitution", "b", "t64", (522, 794), (394, 794))
    e("substitution", "agi_2027")
    e("agi_2027", "ahead")
    e("ahead", "ready", "b", "t-75", (330, 1048), (431, 1048))
    e("near", "triple", "b24", "t")
    e("triple", "three")
    e("near", "finish", "r", "t91", (1150, 744), (1150, 973), (1102, 973))
    e("three", "finish", "b", "t24")
    e("finish", "ready", "b", "t95", (1011, 1053), (601, 1053))
    e("tokens", "count_slots", "b", "t-65", (706, 1227), (841, 1227))
    e("reserve", "count_slots", "b", "t-13")
    e("price", "count_slots", "b", "t69", (1079, 1227), (975, 1227))
    e("count_slots", "slots")
    e("ready", "deploy")
    e("slots", "deploy", "l", "r", (698, 1350), (698, 1266))
    e("deploy", "fleet")
    e("fleet", "compress")
    e("serial_limit", "compress", "l", "r")
    e("compress", "fast")
    e("fast", "leap", "r", "l")
    e("leap", "super_2030", "r", "l")
    p.section(46, 1234, "READING THE GRAPH", 314)
    notes = [
        (
            "All inputs",
            ["An inference needs every incoming", "claim. A missing input blocks it."],
        ),
        (
            "Either route",
            ["Separate inferences into one claim", "are alternatives. One can be enough."],
        ),
        (
            "Objections",
            ["A red bar challenges the step it", "touches. A dashed bar is hypothetical."],
        ),
        (
            "Unsupported forecast",
            ["Neither route currently supplies all", "the reasons the forecast requires."],
        ),
    ]
    for i, (title, lines) in enumerate(notes):
        top = 1275 + i * 82
        p.text(46, top, title, 16, INK, "Helvetica-Bold")
        for j, line in enumerate(lines):
            p.text(46, top + 22 + j * 19, line, 15, QUIET, width=295)
    p.footer(
        "Essays I and II   /   Reviewed 28 Dec 2026   /   Expanded timeline with no extra assumptions   /   Review current"
    )


def power(p):
    p.heading(
        "Could one cluster rival a state's electricity use?",
        "The Oregon citation fails. Washington alone supports the comparison under the reviewer's 90% threshold.",
    )
    p.section(44, 251, "ANNUAL ELECTRICITY USE   /   A CONTINUOUS LOAD", 1156)
    n, e = p.node, p.wire
    n("load", 368, 351, 355, "10 GW drawn|continuously")
    n("hours", 832, 351, 355, "8,760 hours|in a 365-day year")
    n("convert", 600, 501, 375, "Multiply power by time")
    n("energy", 600, 647, 336, "87.6 TWh per year")
    n("oregon", 198, 647, 296, "Oregon citation|27 TWh per year")
    n("washington", 1002, 647, 298, "Washington citation|92 TWh per year")
    n("compare_oregon", 335, 846, 370, "Test against Oregon")
    n("compare_washington", 865, 846, 370, "Test against Washington")
    n(
        "state_scale",
        600,
        1023,
        571,
        "The cluster uses at least 90% of|one cited state's annual electricity",
    )
    e("load", "convert", "b", "t-96", (368, 432), (504, 432))
    e("hours", "convert", "b", "t96", (832, 432), (696, 432))
    e("convert", "energy")
    e("energy", "compare_oregon", "b-83", "t79", (517, 755), (414, 755))
    e("energy", "compare_washington", "b83", "t-79", (683, 755), (786, 755))
    e("oregon", "compare_oregon", "b", "t-95", (198, 765), (240, 765))
    e("washington", "compare_washington", "b", "t95", (1002, 765), (960, 765))
    e("compare_oregon", "state_scale", "b", "t-144", (335, 925), (456, 925))
    e("compare_washington", "state_scale", "b", "t144", (865, 925), (744, 925))
    p.section(44, 1170, "WHAT THE CITED PROFILES SHOW   /   HISTORICAL CONSUMPTION", 1158)
    for i, (key, stat, ratio, copy) in enumerate(
        [
            (
                "oregon",
                "46.7 TWh",
                "187.6%",
                [
                    "The essay gives 27 TWh. Correcting that input",
                    "restores a second route to the same conclusion.",
                ],
            ),
            (
                "washington",
                "92.3 TWh",
                "94.9%",
                [
                    "The essay rounds to 92 TWh. Both readings clear",
                    "90%, but only the rounded one clears 95%.",
                ],
            ),
        ]
    ):
        col = RED if i == 0 else GREEN
        x = 44 + 572 * i
        p.text(x, 1237, key.title(), 26, col, "Helvetica-Bold")
        p.text(x, 1307, stat, 47, INK, "Times-Bold")
        p.text(x, 1350, f"The cluster would use {ratio} of this amount.", 21, QUIET, width=531)
        for j, line in enumerate(copy):
            p.text(x, 1406 + 30 * j, line, 22, INK, width=536)
        p.text(x, 1515, "U.S. Department of Energy profile, page 1", 18, BLUE, "Helvetica-Bold")
        p.line(x, 1525, x + 365, 1525, BLUE, 1)
        url = p.r.claims[key].evidence[0].source
        p.c.linkURL(url, (x, H - 1535, x + 390, H - 1492), relative=1, thickness=0)
    p.footer("Essay IIIa   /   Electricity use   /   28 Dec 2026   /   Original unbound review")


def institutions(p):
    p.heading(
        "From federal involvement to a national AGI project",
        "Two records support federal involvement. A dedicated program to develop AGI requires further judgments.",
    )
    p.section(44, 247, "FEDERAL INVOLVEMENT   /   TWO INDEPENDENT SOURCES", 1158)
    n, e = p.node, p.wire
    n("genesis", 325, 333, 419, "Genesis Mission coordinates|AI for science")
    n(
        "partnership",
        875,
        333,
        425,
        "US security policy calls for|partnerships with frontier labs",
    )
    n("science", 325, 464, 375, "Science coordination")
    n("defense", 875, 464, 375, "National security policy")
    n("engagement", 600, 610, 492, "The US government has taken|an active role in advanced AI")
    n("theft", 240, 802, 390, "Theft of model weights|poses a serious risk")
    n("oversight", 735, 802, 252, "Reliable AI control|remains unresolved")
    n("strategic", 1020, 802, 273, "An AI lead brings a|decisive advantage")
    n("exclusive", 240, 928, 366, "Rule out lighter measures")
    n("recognition", 883, 928, 387, "Infer a common sense of urgency")
    n("security_need", 240, 1048, 381, "Security alone requires|a dedicated AGI project")
    n("alarm", 883, 1048, 425, "Officials agree on the stakes|and the urgency in time")
    n("security_trigger", 358, 1184, 429, "Act on the security need in time")
    n("mobilize", 842, 1184, 420, "Mobilize rapidly as in past crises")
    n(
        "project_2028",
        600,
        1337,
        598,
        "By 2027-28 the US government will organize|a dedicated effort to develop AGI",
    )
    p.section(44, 719, "SECURITY ARGUMENT", 443)
    p.section(623, 719, "MOBILIZATION ARGUMENT", 1156)
    e("genesis", "science")
    e("partnership", "defense")
    e("science", "engagement", "b", "t-125", (325, 533), (475, 533))
    e("defense", "engagement", "b", "t125", (875, 533), (725, 533))
    e("theft", "exclusive")
    e("exclusive", "security_need")
    e("oversight", "recognition", "b", "t-80")
    e("strategic", "recognition", "b", "t80")
    e("recognition", "alarm")
    e("security_need", "security_trigger", "b", "t-118")
    e("engagement", "security_trigger", "b-94", "t148")
    e("engagement", "mobilize", "b-30", "t-148", (570, 1120), (694, 1120))
    e("alarm", "mobilize", "b", "t41")
    e("security_trigger", "project_2028", "b", "t-150", (358, 1250), (450, 1250))
    e("mobilize", "project_2028", "b", "t150", (842, 1250), (750, 1250))
    p.section(44, 1460, "WHAT WOULD CHANGE THE VERDICT?", 1158)
    p.text(
        44,
        1511,
        "Either branch could establish the forecast. Both need a reason why formal cooperation will",
        23,
        width=1112,
    )
    p.text(
        44,
        1545,
        "become a specific development mandate in time. The two federal records leave that step open.",
        23,
        width=1112,
    )
    p.footer("Essay IV   /   The Project   /   28 Dec 2026   /   Original unbound review")


def build():
    PDF.parent.mkdir(exist_ok=True, parents=True)
    canvas = Canvas(str(PDF), pagesize=A3, invariant=1, pageCompression=1)
    canvas.setTitle("Situational Awareness | Argument maps")
    canvas.setAuthor("HoldsUp")
    canvas.setSubject(
        "Three arguments from Leopold Aschenbrenner's Situational Awareness with the December 2026 review"
    )
    for index, ((name, r), draw) in enumerate(
        zip(reports(), (timeline, power, institutions), strict=True), 1
    ):
        if r.context.incomplete_checks or r.context.stale or r.assumptions:
            raise ValueError(f"Recheck the baseline for {name}.")
        dot = render_dot(r)
        native = Counter(re.findall(r'^\s*"([^"]+)" -> "([^"]+)"', dot, re.M))
        if native != Counter((a, b) for a, b, *_ in topology(r)):
            raise ValueError(f"Graphviz structure mismatch for {name}.")
        sheet = Sheet(canvas, r, index, name)
        draw(sheet)
        sheet.finish()
        (HERE / f"{name}.dot").write_text(dot + "\n", encoding="utf-8")
        print(f"{name}  {len(sheet.nodes)} nodes   {len(sheet.edges)} edges   {r.verdict}")
    canvas.save()
    print(PDF)


if __name__ == "__main__":
    build()
