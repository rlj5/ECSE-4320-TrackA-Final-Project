import argparse
from collections import Counter
import csv
from math import ceil, floor, log10
from pathlib import Path
from statistics import median

ORDER = [("same", "idle"), ("same", "busy"),
         ("different", "idle"), ("different", "busy")]

def plot_single_trial(medians, slowdown, destination):
    from PIL import Image, ImageDraw, ImageFont

    image = Image.new("RGB", (1440, 720), "#fafbfc")
    draw = ImageDraw.Draw(image)
    def font(size):
        try:
            return ImageFont.load_default(size=size)
        except TypeError:
            from matplotlib import get_data_path
            return ImageFont.truetype(str(Path(get_data_path()) / "fonts/ttf/DejaVuSans.ttf"), size)

    heading, group, regular, small = (font(size) for size in (49, 34, 28, 24))
    ink, muted, rule = "#17212c", "#455569", "#dbe2e9"
    colors = {"idle": "#697c94", "busy": "#18756e"}
    left, right = 284, 1098
    milliseconds = {key: seconds * 1000 for key, seconds in medians.items()}
    largest = max(milliseconds.values())
    magnitude = floor(log10(largest))
    value_digits = max(0, 3 - magnitude)
    unit = 10 ** magnitude
    tick = next(m * unit for m in (0.2, 0.25, 0.5, 1, 2.5) if m * unit >= largest / 4)
    tick_count = ceil(largest * 1.06 / tick)
    limit = tick * tick_count

    def x_pos(value):
        return round(left + (right - left) * value / limit)

    draw.text((64, 47), "Foreground runtime in the smoke test", font=heading, fill=ink)
    draw.text((67, 116), "One trial per condition  |  Setup check only", font=regular, fill=muted)
    draw.line((66, 169, 1374, 169), fill=rule, width=2)
    draw.text((1260, 194), "Busy vs. idle", font=small, fill=muted, anchor="mt")

    for placement, name, top in (("same", "Same core", 197),
                                  ("different", "Different core", 390)):
        draw.text((64, top), name, font=group, fill=ink)
        for i in range(tick_count + 1):
            x = x_pos(i * tick)
            draw.line((x, top + 49, x, top + 160),
                      fill=muted if i == 0 else rule, width=2)
        for load, offset in (("idle", 74), ("busy", 129)):
            y = top + offset
            value = milliseconds[placement, load]
            end = x_pos(value)
            draw.text((253, y), load.title(), font=regular, fill=ink, anchor="rm")
            draw.rectangle((left, y - 17, end, y + 17), fill=colors[load])
            draw.text((end + 12, y), f"{value:.{value_digits}f}", font=regular, fill=ink, anchor="lm")
        draw.text((1260, top + 101), f"{slowdown[placement]:+.1f}%",
                  font=group, fill=colors["busy"], anchor="mm")

    axis_y = 576
    draw.line((left, axis_y, right, axis_y), fill=rule, width=2)
    for i in range(tick_count + 1):
        value = i * tick
        x = x_pos(value)
        draw.line((x, axis_y, x, axis_y + 9), fill=muted, width=2)
        draw.text((x, axis_y + 18), f"{value:.3g}", font=small, fill=muted, anchor="mt")
    draw.text(((left + right) // 2, 637), "Foreground runtime (ms)",
              font=regular, fill=ink, anchor="mt")
    image.save(destination)


def plot_repeated_trials(samples, medians, slowdown, destination):
    from PIL import Image, ImageDraw, ImageFont

    image = Image.new("RGB", (1440, 800), "#fafbfc")
    draw = ImageDraw.Draw(image)
    def font(size):
        try:
            return ImageFont.load_default(size=size)
        except TypeError:
            from matplotlib import get_data_path
            return ImageFont.truetype(str(Path(get_data_path()) / "fonts/ttf/DejaVuSans.ttf"), size)

    heading, group, regular, small = (font(n) for n in (46, 33, 26, 23))
    ink, muted, rule = "#17212c", "#455569", "#dbe2e9"
    colors = {"idle": "#697c94", "busy": "#18756e"}
    all_ms = [1000 * value for values in samples.values() for value in values]
    span = max(all_ms) - min(all_ms)
    magnitude = 10 ** floor(log10(max(span, 0.001)))
    step = next(m * magnitude for m in (0.2, 0.25, 0.5, 1, 2.5)
                if m * magnitude >= span / 7)
    left, right = 300, 1120
    first = floor(min(all_ms) / step) * step
    last = ceil(max(all_ms) / step) * step
    if last <= first:
        last = first + step

    def x_at(ms):
        return round(left + 14 + (right - left - 28) * (ms - first) / (last - first))

    draw.text((65, 46), "Foreground runtime by core placement and load", font=heading, fill=ink)
    draw.text((66, 113), f"{len(samples[ORDER[0]])} trials per condition   |   Dots are trials, vertical marks are medians",
              font=regular, fill=muted)
    draw.line((65, 162, 1375, 162), fill=rule, width=2)
    draw.text((1260, 194), "Median slowdown", font=small, fill=muted, anchor="mt")
    for placement, name, top in (("same", "Same core", 195),
                                  ("different", "Different core", 395)):
        draw.text((65, top), name, font=group, fill=ink)
        for i in range(round((last - first) / step) + 1):
            x = x_at(first + i * step)
            draw.line((x, top + 53, x, top + 159), fill=rule, width=2)
        for load, offset in (("idle", 75), ("busy", 132)):
            y = top + offset
            color = colors[load]
            draw.text((270, y), load.title(), font=regular, fill=ink, anchor="rm")
            for j, seconds in enumerate(samples[placement, load]):
                x = x_at(1000 * seconds)
                y_dot = y + (j % 5 - 2) * 5
                draw.ellipse((x - 4, y_dot - 4, x + 4, y_dot + 4), fill=color)
            x_med = x_at(1000 * medians[placement, load])
            draw.line((x_med, y - 20, x_med, y + 20), fill=ink, width=4)
        draw.text((1260, top + 104), f"{slowdown[placement]:+.2f}%",
                  font=group, fill=colors["busy"], anchor="mm")

    bottom = 587
    draw.line((left, bottom, right, bottom), fill=rule, width=2)
    for i in range(round((last - first) / step) + 1):
        value = first + i * step
        x = x_at(value)
        draw.line((x, bottom, x, bottom + 7), fill=muted, width=2)
        draw.text((x, bottom + 14), f"{value:g}", font=small, fill=muted, anchor="mt")
    draw.text(((left + right) // 2, 642), "Foreground runtime (ms, zoomed axis)",
              font=regular, fill=ink, anchor="mt")
    delta = slowdown["same"] - slowdown["different"]
    signed_delta = f"{delta:+.2f}"
    draw.text((65, 731), f"Interaction: {signed_delta} percentage points (same-core minus different-core slowdown)",
              font=small, fill=muted)
    image.save(destination)


def summarize(csv_path, output, plot_dir=None):
    with csv_path.open(newline="") as source:
        rows = list(csv.DictReader(source))
    conditions = {(r["placement"], r["load"]) for r in rows}
    if conditions != set(ORDER) or len({r["checksum"] for r in rows}) != 1:
        raise ValueError("Expected four conditions and one checksum")
    if len({r["iterations"] for r in rows}) != 1:
        raise ValueError("Expected the same iteration count in every trial")
    per_round = Counter((r["rep"], r["placement"], r["load"]) for r in rows)
    if any(per_round[(rep, *condition)] != 1 for rep in {r["rep"] for r in rows}
           for condition in ORDER):
        raise ValueError("Expected each round to contain each condition exactly once")
    samples = {condition: [float(r["seconds"]) for r in rows
                           if (r["placement"], r["load"]) == condition]
               for condition in ORDER}
    if any(value <= 0 for values in samples.values() for value in values):
        raise ValueError("Expected positive elapsed times")
    medians = {condition: median(values) for condition, values in samples.items()}
    slowdown = {placement: 100 * (medians[placement, "busy"] / medians[placement, "idle"] - 1)
                for placement in ("same", "different")}
    interaction = slowdown["same"] - slowdown["different"]
    idle_difference = 100 * (medians["different", "idle"] / medians["same", "idle"] - 1)
    output.mkdir(parents=True, exist_ok=True)
    with (output / "summary.csv").open("w", newline="") as file:
        writer = csv.writer(file)
        writer.writerow(["placement", "trials_per_condition", "idle_median_s",
                         "busy_median_s", "slowdown_pct"])
        for placement in ("same", "different"):
            writer.writerow([placement, len(samples[placement, "idle"]),
                             medians[placement, "idle"], medians[placement, "busy"],
                             slowdown[placement]])
    text = (
        f"Same-core slowdown: {slowdown['same']:.2f}%\n"
        f"Different-core slowdown: {slowdown['different']:.2f}%\n"
        f"Interaction: {interaction:.2f} percentage points\n"
        f"Different-core idle runtime versus same-core idle runtime: {idle_difference:+.2f}%\n"
    )
    (output / "effects.txt").write_text(text)
    print(text, end="")

    plot_dir = output if plot_dir is None else plot_dir
    plot_dir.mkdir(parents=True, exist_ok=True)
    destination = plot_dir / "smt-interaction.png"
    if len(samples[ORDER[0]]) == 1:
        plot_single_trial(medians, slowdown, destination)
        return

    plot_repeated_trials(samples, medians, slowdown, destination)

if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Summarize an A1 trial CSV and regenerate the plot")
    parser.add_argument("trials", type=Path)
    parser.add_argument("--out", type=Path)
    parser.add_argument("--plot-dir", type=Path, help="directory for the generated plot")
    args = parser.parse_args()
    summarize(args.trials, args.out or args.trials.parent, args.plot_dir)

