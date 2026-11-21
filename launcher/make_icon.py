from __future__ import annotations

import math
from pathlib import Path

from PIL import Image, ImageDraw


def _wave_points(
    size: int,
    y_center: float,
    amp: float,
    freq: float,
    phase: float,
    thickness: float,
) -> list[tuple[float, float]]:
    margin = size * 0.14
    x0 = margin
    x1 = size - margin
    steps = 96
    top: list[tuple[float, float]] = []
    bot: list[tuple[float, float]] = []
    for i in range(steps + 1):
        t = i / steps
        x = x0 + (x1 - x0) * t
        env = math.sin(math.pi * t) ** 0.75
        y = size * y_center + math.sin(t * math.pi * freq + phase) * (size * amp) * env
        half_w = size * thickness * (0.45 + 0.55 * env)
        top.append((x, y - half_w))
        bot.append((x, y + half_w))
    return top + list(reversed(bot))


def build_icon(out_path: Path) -> None:
    size = 512
    img = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    draw = ImageDraw.Draw(img)

    pad = 20
    radius = 104
    draw.rounded_rectangle(
        (pad, pad, size - pad, size - pad),
        radius=radius,
        fill=(11, 12, 16, 255),
        outline=(31, 41, 55, 255),
        width=10,
    )

    # Subtle inner radial-like highlight disc
    draw.ellipse(
        (size * 0.18, size * 0.18, size * 0.82, size * 0.82),
        fill=(16, 185, 129, 22),
    )

    # Three layered drifting waves (far -> mid -> near)
    layers = [
        (0.36, 0.085, 2.2, 0.3, 0.042, (6, 95, 70, 235)),
        (0.51, 0.105, 2.0, 1.4, 0.052, (16, 185, 129, 255)),
        (0.66, 0.080, 2.3, 2.5, 0.040, (110, 231, 183, 245)),
    ]
    for yc, amp, freq, phase, thick, color in layers:
        pts = _wave_points(size, yc, amp, freq, phase, thick)
        draw.polygon(pts, fill=color)

    master = img.resize((256, 256), Image.Resampling.LANCZOS)
    sizes = [(256, 256), (128, 128), (64, 64), (48, 48), (32, 32), (16, 16)]
    out_path.parent.mkdir(parents=True, exist_ok=True)
    master.save(out_path, format="ICO", sizes=sizes)


if __name__ == "__main__":
    ico_path = Path(__file__).resolve().parent / "app.ico"
    build_icon(ico_path)
    print(f"Generated {ico_path}")
