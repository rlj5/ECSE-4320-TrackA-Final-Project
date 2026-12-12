from math import ceil, floor, log10, log2
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

INK, MUTED, RULE = "#17252e", "#405565", "#d8e2e8"
BLUE, ORANGE, ROOF = "#176f9b", "#b65225", "#26343e"

def font(size):
    try:
        return ImageFont.load_default(size=size)
    except TypeError:
        from matplotlib import get_data_path
        return ImageFont.truetype(str(Path(get_data_path()) / "fonts/ttf/DejaVuSans.ttf"), size)

def canvas(title, subtitle, height):
    image = Image.new("RGB", (1600, height), "#ffffff")
    draw = ImageDraw.Draw(image, "RGBA")
    draw.text((68, 45), title, font=font(48), fill=INK)
    draw.text((70, 108), subtitle, font=font(25), fill=MUTED)
    draw.line((70, 163, 1530, 163), fill=RULE, width=2)
    return image, draw

def scale(lo, hi, start, end, transform=log10):
    minimum, maximum = transform(lo), transform(hi)
    return lambda v: round(start + (end - start) *
                           (transform(v) - minimum) / (maximum - minimum))

def grid(draw, bounds, x_at, y_at, x_ticks, y_ticks, show_y=True, show_x=True):
    l, t, r, b = bounds
    for tick in x_ticks:
        x = x_at(tick)
        draw.line((x, t, x, b), fill=RULE, width=2)
        if show_x:
            draw.text((x, b + 16), f"{tick:g}", font=font(23), fill=MUTED, anchor="mt")
    for tick in y_ticks:
        y = y_at(tick)
        draw.line((l, y, r, y), fill=RULE, width=2)
        if show_y:
            draw.text((l - 15, y), f"{tick:g}", font=font(23), fill=MUTED, anchor="rm")
    draw.line((l, t, l, b, r, b), fill=MUTED, width=2)

def rotated_label(image, label, x, y):
    face = font(25)
    box = face.getbbox(label)
    layer = Image.new("RGBA", (box[2] + 8, box[3] - box[1] + 8))
    ImageDraw.Draw(layer).text((4, 4 - box[1]), label, font=face, fill=INK)
    turned = layer.rotate(90, expand=True)
    image.paste(turned, (x, y - turned.height // 2), turned)

FILTERS = {
    "bloom": ("Blocked Bloom", "#176f9b", "circle"),
    "xor": ("XOR", "#18756e", "square"),
    "cuckoo": ("Cuckoo", "#b65225", "triangle"),
}
BASELINE_SETTINGS = {"bloom": (12, 6), "xor": (12, 0), "cuckoo": (12, 0)}
LOOKUP_METRICS = (
    ("median_mqueries_s", "Throughput (M queries/s)"),
    ("median_p95_ns", "p95 latency (ns)"),
    ("median_p99_ns", "p99 latency (ns)"),
)

def mark(draw, xy, color, shape, hollow=False):
    x, y = xy
    box = x-8, y-8, x+8, y+8
    fill = "#ffffff" if hollow else color
    if shape == "circle":
        draw.ellipse(box, fill=fill, outline=color, width=2)
    elif shape == "square":
        draw.rectangle(box, fill=fill, outline=color, width=2)
    else:
        draw.polygon([(x,y-9),(x-9,y+8),(x+9,y+8)],fill=fill,outline=color,width=2)

def linear(value):
    return value

def legend(draw, entries):
    x,y=72,201
    face=font(24)
    for name,color,shape in entries:
        mark(draw,(x+14,y),color,shape)
        draw.text((x+35,y),name,font=face,fill=INK,anchor="lm")
        x+=75+round(draw.textlength(name,font=face))

def space_chart(rows, n, destination):
    image,draw=canvas(f"Space versus false positives: {n:,} keys",
                      "Labels show Bloom bits/key : hashes, or fingerprint bits for XOR and Cuckoo",
                      880)
    legend(draw,FILTERS.values())
    values=[r["fpr_pct"] or r["zero_hit_upper_95_pct"] for r in rows]
    x=[r["bits_per_entry"] for r in rows]
    low_y=min(min(values),0.1)/1.7
    high_y=max(max(values),5)*1.4
    low_x=max(0,min(x)-2)
    high_x=max(x)+3
    l,t,r,b=155,260,1410,715
    x_at=scale(low_x,high_x,l,r,linear)
    y_at=scale(low_y,high_y,b,t)
    ticks=[10.0**n for n in range(ceil(log10(low_y)),floor(log10(high_y))+1)]
    grid(draw,(l,t,r,b),x_at,y_at,
         [v for v in range(5,50,5) if low_x<=v<=high_x],ticks)
    for target in (5,1,0.1):
        y_tick=y_at(target)
        for xpos in range(l,r,14):
            draw.line((xpos,y_tick,min(xpos+7,r),y_tick),fill="#677687",width=2)
        draw.text((r+16,y_tick),f"{target:g}% target",font=font(21),fill=MUTED,anchor="lm")
    markers = []
    for row in rows:
        name=row["filter"]
        _,color,shape=FILTERS[name]
        xy=x_at(row["bits_per_entry"]),y_at(row["fpr_pct"] or row["zero_hit_upper_95_pct"])
        mark(draw,xy,color,shape,hollow=not row["fpr_pct"])
        text=str(row["width"])
        if name=="bloom":
            text+=f":{row['hashes']}"
        markers.append((xy, text))
    face = font(20)
    occupied = [(px-9,py-9,px+9,py+9) for (px,py), _ in markers]
    for (px,py), text in markers:
        label_width = round(draw.textlength(text, font=face))
        candidates = ((px+12,py-18),(px-label_width-12,py-18),
                      (px+12,py+6),(px-label_width-12,py+6),(px+15,py-34))
        for x,y in candidates:
            box = (x-2,y-2,x+label_width+2,y+22)
            if l<=box[0] and box[2]<=r and t<=box[1] and box[3]<=b and not any(
                box[0]<area[2] and box[2]>area[0] and box[1]<area[3] and box[3]>area[1]
                for area in occupied
            ):
                draw.text((x,y),text,font=face,fill=INK,anchor="lt")
                occupied.append(box)
                break
        else:
            draw.text((px+13,py-11),text,font=face,fill=INK,anchor="lm")
    rotated_label(image,"False-positive rate (%, log scale)",56,(t+b)//2)
    draw.text(((l+r)//2,790),"Allocated bits per inserted key",font=font(26),fill=INK,anchor="mt")
    if any(not row["fpr_pct"] for row in rows):
        draw.text((l,839),"Hollow symbol: zero observed false positives, shown at its 95% upper bound.",
                  font=font(21),fill=MUTED)
    image.save(destination)

def upper_ticks(values, steps):
    high=max(values)
    if high<=0:
        return 1,[0,1]
    unit=10**floor(log10(high/steps))
    inc=next(k*unit for k in (1,2,2.5,5,10) if k*unit>=high/steps)
    last=max(1,ceil(high*1.06/inc))
    return last*inc,[i*inc for i in range(last+1)]

def panel(draw, bounds, series, title, x_ticks, x_pad, maximum=None,
          shared_axis=None, unreached=(), show_x=True):
    l,t,r,b=bounds
    axis_high,y_ticks=(shared_axis or
                       upper_ticks([y for _,_,points in series for _,y in points],4))
    if maximum is not None and axis_high > maximum:
        axis_high=maximum
        y_ticks=[y for y in y_ticks if y <= maximum]
    x_at=scale(x_ticks[0]-x_pad,x_ticks[-1]+x_pad,l,r,linear)
    y_at=scale(0,axis_high,b,t,linear)
    grid(draw,bounds,x_at,y_at,x_ticks,y_ticks,show_x=show_x)
    if title:
        draw.text((l,t-47),title,font=font(26),fill=INK)
    for color,shape,points in series:
        coords=[(x_at(x),y_at(y)) for x,y in points]
        if len(coords)>1:
            draw.line(coords,fill=color,width=4)
        for loc in coords:
            mark(draw,loc,color,shape)
    for color,shape,x,y in unreached:
        mark(draw,(x_at(x),y_at(y)),color,shape,hollow=True)

def lookup_series(data, field):
    series = []
    for name, (_, color, shape) in FILTERS.items():
        rows = sorted((r for r in data if r["filter"] == name),
                      key=lambda r: r["negative_pct"])
        series.append((color, shape, [(r["negative_pct"], r[field]) for r in rows]))
    return series

def lookup_chart(rows,n,destination,settings=None):
    if settings is None:
        settings = BASELINE_SETTINGS
        title = f"Lookup workload: {n:,} keys"
        subtitle = "Bloom uses 12 bits/key. XOR and Cuckoo use 12-bit fingerprints."
    else:
        title = f"Lookup at a 1% false-positive ceiling: {n:,} keys"
        subtitle = "For each filter, the smallest tested table meeting the 1% ceiling."
    data = [r for r in rows if (r["width"], r["hashes"]) == settings[r["filter"]]]
    image,draw=canvas(title,subtitle,760)
    entries = []
    for name,(label,color,shape) in FILTERS.items():
        example = next(r for r in data if r["filter"] == name)
        entries.append((f"{label} ({example['fpr_pct']:.3g}% FPR)",color,shape))
    legend(draw,entries)
    latency_axis = upper_ticks([r[field] for r in data
                                for field in ("median_p95_ns","median_p99_ns")],4)
    for i,(field,title) in enumerate(LOOKUP_METRICS):
        x=101+507*i
        panel(draw,(x,305,x+445,610),lookup_series(data, field),title,[0,50,90],6,
              shared_axis=latency_axis if i else None)
    draw.text((800,678),"Negative queries (%)",font=font(27),fill=INK,anchor="mt")
    draw.text((101,725),"p95 and p99 share a scale and use sampled lookups. Throughput uses a separate pass.",
              font=font(21),fill=MUTED)
    image.save(destination)

def ceiling_comparison_chart(cases, destination):
    image, draw = canvas("Lookup performance under a 1% false-positive ceiling",
                         "Smallest tested table per filter and key count", 1090)
    legend(draw, FILTERS.values())
    all_rows = [r for _, rows in cases for r in rows]
    throughput_axis = upper_ticks([r["median_mqueries_s"] for r in all_rows], 4)
    latency_axis = upper_ticks([r[field] for r in all_rows
                               for field in ("median_p95_ns", "median_p99_ns")], 4)
    for i, (n, rows) in enumerate(sorted(cases)):
        row_top = 366 + i * 313
        fprs = {r["filter"]: r["fpr_pct"] for r in rows}
        details = "  |  ".join(f"{label} {fprs[name]:.3g}%"
                               for name, (label, _, _) in FILTERS.items())
        heading_y = row_top - (51 if i else 96)
        draw.text((101, heading_y), f"{n:,} keys", font=font(28), fill=INK)
        draw.text((1518, heading_y+5), f"Measured FPR  |  {details}", font=font(22),
                  fill=MUTED, anchor="rt")
        for j, (field, title) in enumerate(LOOKUP_METRICS):
            x = 101 + 507 * j
            panel(draw, (x, row_top, x+445, row_top+235), lookup_series(rows, field),
                  "" if i else title, [0, 50, 90], 6,
                  shared_axis=latency_axis if j else throughput_axis, show_x=bool(i))
    draw.text((800, 1000), "Negative queries (%)", font=font(27), fill=INK, anchor="mt")
    draw.text((101, 1050), "Both sizes use the same scales. Tail latency uses sampled lookups from a separate pass.",
              font=font(21), fill=MUTED)
    image.save(destination)

def update_chart(rows,destination):
    image,draw=canvas("Cuckoo filter updates near capacity",
                      "Achieved occupancy is measured before the update batch",1060)
    widths=sorted({r["width"] for r in rows})
    colors=["#176f9b","#18756e","#b65225"]
    styles={w:(f"{w}-bit fingerprints",colors[i],("circle","square","triangle")[i])
            for i,w in enumerate(widths)}
    legend(draw,styles.values())
    axes=(
        ("median_accepted_mops","Successful inserts (M/s)"),
        ("median_delete_mops","Known-member deletes (M/s)"),
        ("median_failure_pct","Failed insert attempts (%)"),
        ("median_kicks_per_attempt","Kicks per insert attempt"),
    )
    has_unreached = False
    for i,(field,title) in enumerate(axes):
        series=[]
        unreached=[]
        for w,(_,color,shape) in styles.items():
            data=sorted((r for r in rows if r["width"]==w and r[field]!=""),
                        key=lambda r:r["achieved_load_pct"])
            series.append((color,shape,[(r["achieved_load_pct"],r[field]) for r in data]))
            unreached.extend((color,shape,r["achieved_load_pct"],r[field]) for r in data
                             if r["target_load_pct"] - r["achieved_load_pct"] > 0.05)
        l=130+747*(i%2)
        t=300+330*(i//2)
        maximum = {"median_failure_pct": 100, "median_kicks_per_attempt": 128}.get(field)
        panel(draw,(l,t,l+625,t+232),series,title,[50,60,70,80,90,100],2,
              maximum,unreached=unreached)
        has_unreached |= bool(unreached)
    draw.text((800,946),"Achieved starting occupancy (%)",font=font(27),fill=INK,anchor="mt")
    if has_unreached:
        targets = ", ".join(f"{target:g}%" for target in sorted({
            r["target_load_pct"] for r in rows
            if r["target_load_pct"] - r["achieved_load_pct"] > 0.05}))
        draw.text((130,1001),f"Hollow markers show unreached targets ({targets}) at achieved occupancy.",
                  font=font(22),fill=MUTED)
    image.save(destination)
