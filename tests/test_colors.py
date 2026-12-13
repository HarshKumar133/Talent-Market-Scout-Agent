"""Audit static and generated UI colours, including inline SVG and JS."""

import colorsys
import re
from pathlib import Path


def red(rgb):
    hue, saturation, _ = colorsys.rgb_to_hsv(*(n / 255 for n in rgb))
    return saturation > 0.12 and (hue * 360 < 22 or hue * 360 > 335)


def test_no_red():
    root = Path("frontend")
    for path in [
        *root.glob("*.*"),
        *root.glob("public/*.svg"),
        *root.glob("dist/**/*"),
    ]:
        if path.suffix not in {".css", ".html", ".js", ".svg"}:
            continue
        data = path.read_text().lower()
        assert not re.search(
            r"\b(red|crimson|coral|rose|tomato|salmon|firebrick|maroon|pink|hotpink|indianred|darkred)\b",
            data,
        ), path
        for token in re.findall(r"#([a-f0-9]{3,8})\b", data):
            if len(token) not in {3, 4, 6, 8}:
                continue
            digits = "".join(c * 2 for c in token) if len(token) < 5 else token
            assert not red(bytes.fromhex(digits[:6])), (path, token)
        for kind, values in re.findall(r"(rgb|hsl)a?\(([^)]+)\)", data):
            raw = re.findall(r"[-.\d]+%?", values)[:3]
            a, b, c = [float(v.rstrip("%")) for v in raw]
            if kind == "hsl":
                rgb = [
                    x * 255
                    for x in colorsys.hls_to_rgb(a % 360 / 360, c / 100, b / 100)
                ]
            else:
                rgb = [
                    x * (2.55 if "%" in v else 1)
                    for x, v in zip([a, b, c], raw, strict=True)
                ]
            assert not red(rgb), (path, values)
