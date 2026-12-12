from math import ceil, floor, log10, log2
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

INK, MUTED, RULE = "#17252e", "#405565", "#d8e2e8"
BLUE, ORANGE, ROOF = "#176f9b", "#b65225", "#26343e"
TABLE_METRICS = (
    ("median_mops", "Throughput (M ops/s)"),
    ("speedup", "Speedup (times baseline)"),
    ("median_p95_ns", "p95 latency (microseconds)"),
    ("median_p99_ns", "p99 latency (microseconds)"),
)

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

def point(draw, xy, color, radius=8):
    x, y = xy
    draw.ellipse((x - radius, y - radius, x + radius, y + radius), fill=color)

def rotated_label(image, label, x, y):
    face = font(25)
    box = face.getbbox(label)
    layer = Image.new("RGBA", (box[2] + 8, box[3] - box[1] + 8))
    ImageDraw.Draw(layer).text((4, 4 - box[1]), label, font=face, fill=INK)
    turned = layer.rotate(90, expand=True)
    image.paste(turned, (x, y - turned.height // 2), turned)

def linear(value):
    return value

def legend(draw, entries, y=201):
    x=72
    face=font(24)
    for text,color in entries:
        draw.line((x,y,x+35,y),fill=color,width=5)
        point(draw,(x+17,y),color)
        draw.text((x+49,y),text,font=face,fill=INK,anchor="lm")
        x+=85+round(draw.textlength(text,font=face))

def upper_ticks(high, steps=5):
    unit=10**floor(log10(high/steps))
    step=next(k*unit for k in (1,2,2.5,5,10) if k*unit>=high/steps)
    count=ceil(high*1.07/step)
    return count*step, [i*step for i in range(count+1)]

def trial_label(count):
    return f"{count} trial" if count == 1 else f"{count} trials"

def table_panels(draw, rows, scale_rows, boxes, show_titles=True, show_x=True):
    workers=sorted({r["threads"] for r in rows})
    y_latency=[r[k]/1000 for r in scale_rows for k in ("median_p95_ns","median_p99_ns")]
    lat_lo=min(y_latency)/1.35
    lat_hi=max(y_latency)*1.3
    lat_ticks=[m*10.0**i for i in range(floor(log10(lat_lo)),ceil(log10(lat_hi))+1)
               for m in (1,3) if lat_lo<=m*10.0**i<=lat_hi]
    colors={"global":BLUE,"striped":ORANGE}
    series={lock:sorted((r for r in rows if r["lock"]==lock),key=lambda r:r["threads"])
            for lock in colors}
    for i, ((field, title), (left, top, right, bottom)) in enumerate(zip(TABLE_METRICS, boxes)):
        xp=scale(workers[0]-.25,workers[-1]+.25,left,right,linear)
        if i<2:
            high,ticks=upper_ticks(max(r["max_mops" if i==0 else field] for r in scale_rows))
            yp=scale(0,high,bottom,top,linear)
            if i==1 and not any(abs(t-1)<1e-9 for t in ticks):
                ticks=sorted([*ticks,1])
        else:
            yp=scale(lat_lo,lat_hi,bottom,top)
            ticks=lat_ticks
        grid(draw,(left,top,right,bottom),xp,yp,workers,ticks,show_x=show_x)
        if show_titles:
            draw.text((left,top-44),title,font=font(25),fill=INK)
        if i==1:
            y=yp(1)
            for x in range(left,right,16):
                draw.line((x,y,min(x+8,right),y),fill=MUTED,width=2)
        for lock,data in series.items():
            color=colors[lock]
            if i==0 and rows[0]["repetitions"]>1:
                upper=[(xp(r["threads"]),yp(r["max_mops"])) for r in data]
                lower=[(xp(r["threads"]),yp(r["min_mops"])) for r in reversed(data)]
                draw.polygon(upper+lower,fill=(*bytes.fromhex(color[1:]),32))
            dots=[(xp(r["threads"]),yp(r[field]/1000 if i>=2 else r[field])) for r in data]
            draw.line(dots,fill=color,width=4)
            for xy in dots:
                point(draw,xy,color,radius=7)

def table_chart(rows, keys, workload, pattern, destination, scale_rows=None):
    workload_name={"lookup":"Lookup-only","insert":"Insert-only","erase":"Erase-heavy",
                   "mixed":"Mixed (70% lookup, 30% update)"}[workload]
    image,draw=canvas(f"{workload_name} | {keys:,} initial keys",
                      f"{'Hot-stripe' if pattern == 'hot' else 'Uniform'} key selection"
                      f"   |   {trial_label(rows[0]['repetitions'])} per configuration",1100)
    legend(draw,[("Global mutex",BLUE),("64 striped locks",ORANGE)])
    if rows[0]["repetitions"]>1:
        draw.text((1520,201),"Throughput shading: min to max",font=font(22),fill=MUTED,anchor="rm")
    boxes = []
    for i in range(len(TABLE_METRICS)):
        left, top = 145 + 743 * (i % 2), 296 + 370 * (i // 2)
        boxes.append((left, top, left + 620, top + 268))
    table_panels(draw, rows, rows if scale_rows is None else scale_rows, boxes)
    draw.text((800,1000),"Worker threads",font=font(26),fill=INK,anchor="mt")
    scale_note = ("Axis limits match the uniform and hot-stripe plots. Latency uses a log scale."
                  if scale_rows is not rows else
                  "Latency panels share a log scale. Speedup is relative to each lock's one-worker result.")
    draw.text((144,1050),scale_note,
              font=font(21),fill=MUTED)
    image.save(destination)

def mixed_comparison_chart(rows, keys, destination):
    image, draw = canvas("Lock scaling under uniform and hot-stripe access",
                         f"{keys:,} initial keys  |  Mixed workload of 70% lookups and 30% updates",
                         1080)
    legend(draw, [("Global mutex", BLUE), ("64 striped locks", ORANGE)])
    draw.text((1520, 201), "Throughput shading: trial min to max", font=font(22),
              fill=MUTED, anchor="rm")
    for i, (pattern, label) in enumerate((("uniform", "Uniform keys"), ("hot", "Hot stripe"))):
        top = 351 + i * 313
        draw.text((101, top - (51 if i else 94)), label, font=font(29), fill=INK)
        boxes = [(101 + 377*j, top, 384 + 377*j, top + 230)
                 for j in range(len(TABLE_METRICS))]
        table_panels(draw, [row for row in rows if row["pattern"] == pattern], rows, boxes,
                     show_titles=not i, show_x=bool(i))
    draw.text((800, 985), "Worker threads", font=font(26), fill=INK, anchor="mt")
    draw.text((101, 1037), "Rows share axes. Latency uses a log scale. Speedup uses each lock's own one-worker result.",
              font=font(21), fill=MUTED)
    image.save(destination)

def sharing_chart(rows, destination):
    repetitions=rows[0]["repetitions"]
    subtitle=(f"{trial_label(repetitions)} per point   |   One private counter per worker"
              f"   |   {rows[0]['cache_line_bytes']}-byte cache lines")
    image,draw=canvas("False sharing: compact vs. padded counters",subtitle,855)
    legend(draw,[("Compact",BLUE),("Padded",ORANGE)])
    workers=sorted({r["threads"] for r in rows})
    y_hi,ticks=upper_ticks(max(r["max_minc_s"] for r in rows))
    l,t,right,b=157,270,1510,678
    xp=scale(workers[0]-.3,workers[-1]+.3,l,right,linear)
    yp=scale(0,y_hi,b,t,linear)
    grid(draw,(l,t,right,b),xp,yp,workers,ticks)
    for layout,color in (("compact",BLUE),("padded",ORANGE)):
        series=sorted((r for r in rows if r["layout"]==layout),key=lambda r:r["threads"])
        dots=[]
        shift=-10 if layout=="compact" else 10
        for row in series:
            x=xp(row["threads"])+shift
            high,low=yp(row["max_minc_s"]),yp(row["min_minc_s"])
            y=yp(row["median_minc_s"])
            dots.append((x,y))
            if repetitions>1:
                draw.line((x,high,x,low),fill=color,width=3)
                for cap in (high,low):
                    draw.line((x-10,cap,x+10,cap),fill=color,width=3)
        draw.line(dots,fill=color,width=4)
        for xy in dots:
            point(draw,xy,color)
    rotated_label(image,"Million increments per second",57,(t+b)//2)
    draw.text((830,752),"Worker threads",font=font(26),fill=INK,anchor="mt")
    if repetitions>1:
        draw.text((l,810),"Points show medians. Whiskers show the minimum and maximum trial throughput.",
                  font=font(22),fill=MUTED)
    image.save(destination)
