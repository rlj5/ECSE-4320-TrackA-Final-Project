from math import ceil, floor, log10, log2
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

INK, MUTED, RULE = "#17252e", "#405565", "#d8e2e8"
BLUE, ORANGE, ROOF = "#176f9b", "#b65225", "#26343e"
KERNELS = {"dense": "Dense GEMM", "csr": "CSR SpMM"}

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

def grid(draw, bounds, x_at, y_at, x_ticks, y_ticks, show_y=True):
    l, t, r, b = bounds
    for tick in x_ticks:
        x = x_at(tick)
        draw.line((x, t, x, b), fill=RULE, width=2)
        draw.text((x, b + 16), f"{tick:g}", font=font(23), fill=MUTED, anchor="mt")
    for tick in y_ticks:
        y = y_at(tick)
        draw.line((l, y, r, y), fill=RULE, width=2)
        if show_y:
            draw.text((l - 15, y), f"{tick:g}", font=font(23), fill=MUTED, anchor="rm")
    draw.line((l, t, l, b, r, b), fill=MUTED, width=2)

def whisker(draw, x, y_a, y_b, color):
    """Vertical min-max whisker with caps between pixel rows y_a and y_b."""
    lo, hi = sorted((y_a, y_b))
    draw.line((x, lo, x, hi), fill=color, width=2)
    for y in (lo, hi):
        draw.line((x - 6, y, x + 6, y), fill=color, width=2)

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

def layout_chart(rows, destination):
    example = rows[0]
    subtitle = (f"{example['m']} x {example['k']} A by {example['k']} x {example['n']} B"
                f"   |   {example['density_pct']:.2f}% A density   |   {example['threads']} threads")
    image, draw = canvas("Matrix B storage and tile width", subtitle, 800)
    draw.line((72, 199, 112, 199), fill=BLUE, width=5)
    point(draw, (92, 199), BLUE)
    draw.text((125, 199), "B stored row-major", font=font(24), fill=INK, anchor="lm")
    draw.line((420, 199, 460, 199), fill=ORANGE, width=5)
    point(draw, (440, 199), ORANGE)
    draw.text((473, 199), "B stored column-major", font=font(24), fill=INK, anchor="lm")
    draw.text((1518, 199), "Shared log scale for both panels", font=font(23),
              fill=MUTED, anchor="rm")

    widths = sorted({r["tile"] for r in rows})
    values = [1000 * r[key] for r in rows for key in ("min_s", "max_s")]
    low, high = min(values) / 1.18, max(values) * 1.18
    ticks = sorted(factor * 10.0**power for power in range(floor(log10(low)), ceil(log10(high))+1)
                   for factor in (1, 3) if low <= factor * 10.0**power <= high)
    top, bottom = 277, 654
    y_at = scale(low, high, bottom, top)
    x_lo, x_hi = widths[0] / 1.2, widths[-1] * 1.2
    for index, kernel in enumerate(KERNELS):
        left = 159 + 713 * index
        right = left + 643
        bounds = left, top, right, bottom
        x_at = scale(x_lo, x_hi, left, right, log2)
        grid(draw, bounds, x_at, y_at, widths, ticks, show_y=index == 0)
        draw.text((left, 238), KERNELS[kernel], font=font(30), fill=INK)
        for kind, color in (("row", BLUE), ("column", ORANGE)):
            series = sorted((r for r in rows if r["kernel"] == kernel and r["layout"] == kind),
                            key=lambda r: r["tile"])
            points = [(x_at(r["tile"]), y_at(1000 * r["median_s"])) for r in series]
            draw.line(points, fill=color, width=5)
            for r, xy in zip(series, points):
                whisker(draw, xy[0], y_at(1000 * r["min_s"]), y_at(1000 * r["max_s"]), color)
                point(draw, xy, color)
    rotated_label(image, "Median kernel runtime (ms)", 63, (top + bottom) // 2)
    draw.text((836, 728), "Tile width (output columns of C per block)", font=font(27),
              fill=INK, anchor="mt")
    draw.text((72, 765), "Dots are medians; whiskers span the minimum to maximum of the repeated timings.",
              font=font(21), fill=MUTED)
    image.save(destination)

def decade_ticks(lo, hi):
    return [10.0**p for p in range(ceil(log10(lo)), floor(log10(hi)) + 1)]

def roofline_chart(rows, bandwidth, peak, threads, destination):
    image, draw = canvas("Roofline: throughput vs. arithmetic intensity",
                         f"{threads} threads   |   Density and working-set sweeps   |   Log scales", 910)
    knee = peak / bandwidth
    points = [r for r in rows if r["intensity"] > 0]
    low = min(knee, min(r["intensity"] for r in points)) / 2
    high = max(knee, max(r["intensity"] for r in points)) * 2
    y_lo = min(bandwidth * low, min(r["gflops"] for r in points)) / 1.4
    y_hi = max(peak, max(r["gflops"] for r in points)) * 1.6
    l, t, r, b = 159, 274, 1510, 735
    x_at, y_at = scale(low, high, l, r), scale(y_lo, y_hi, b, t)
    grid(draw, (l, t, r, b), x_at, y_at, decade_ticks(low, high), decade_ticks(y_lo, y_hi))
    draw.line(((x_at(low), y_at(bandwidth * low)), (x_at(knee), y_at(peak)),
               (x_at(high), y_at(peak))), fill=ROOF, width=5)
    for kernel, color in (("dense", (23, 111, 155, 170)), ("csr", (182, 82, 37, 170))):
        for row in points:
            if row["kernel"] == kernel:
                point(draw, (x_at(row["intensity"]), y_at(row["gflops"])), color)
    point(draw, (83, 201), BLUE)
    draw.text((106, 201), KERNELS["dense"], font=font(24), fill=INK, anchor="lm")
    point(draw, (310, 201), ORANGE)
    draw.text((333, 201), KERNELS["csr"], font=font(24), fill=INK, anchor="lm")
    draw.line((527, 201, 565, 201), fill=ROOF, width=5)
    draw.text((580, 201), f"Modeled DRAM roof ({bandwidth:.2f} GB/s triad)",
              font=font(24), fill=INK, anchor="lm")
    draw.text((x_at(high) - 5, y_at(peak) - 15), f"Estimated compute ceiling: {peak:g} GFLOP/s",
              font=font(23), fill=ROOF, anchor="rb")
    rotated_label(image, "Achieved throughput (GFLOP/s)", 59, (b + t) // 2)
    draw.text(((l + r) // 2, 800), "Estimated arithmetic intensity (FLOP per byte of matrix footprint)",
              font=font(25), fill=INK, anchor="mt")
    draw.text((l, 859), "Intensity uses matrix footprint to estimate bytes transferred. Cache reuse can put points above the DRAM roof.",
              font=font(23), fill=MUTED)
    image.save(destination)

def legend(draw, entries, y=201):
    x = 72
    face = font(24)
    for name, color in entries:
        draw.line((x, y, x + 38, y), fill=color, width=5)
        point(draw, (x + 19, y), color)
        draw.text((x + 53, y), name, font=face, fill=INK, anchor="lm")
        x += 88 + round(draw.textlength(name, font=face))

def numeric(value):
    return value

def density_series(draw, series, brackets, x_at, y_at):
    for kernel, color in (("dense", BLUE), ("csr", ORANGE)):
        rows = [r for r in series[kernel] if r["density_pct"] > 0]
        dots = [(x_at(r["density_pct"]), y_at(1000 * r["median_s"])) for r in rows]
        for i, (first, second) in enumerate(zip(rows, rows[1:])):
            if (first["density_pct"], second["density_pct"]) not in brackets:
                draw.line(dots[i:i+2], fill=color, width=4)
        for (x, y), row in zip(dots, rows):
            low, high = (y_at(1000 * row[field]) for field in ("min_s", "max_s"))
            draw.line((x, low, x, high), fill=color, width=2)
            for cap in (low, high):
                draw.line((x-5, cap, x+5, cap), fill=color, width=2)
            point(draw, (x, y), color, radius=6)

def density_chart(series, brackets, ties, shape, destination):
    m, k, n, pattern = shape
    data = [r for rows in series.values() for r in rows if r["density_pct"] > 0]
    title = "Crossover follow-up" if min(r["density_pct"] for r in data) >= 40 else "Full density sweep"
    image, draw = canvas(title,
                         f"{m} x {k} A by {k} x {n} B   |   {pattern.title()} nonzeros"
                         f"   |   {data[0]['threads']} threads", 850)
    legend(draw, [(KERNELS["dense"], BLUE), (KERNELS["csr"], ORANGE)])
    legend_text = "Shaded band: crossover bracket" if brackets else "No crossover in sampled medians"
    draw.text((1520, 201), legend_text, font=font(23), fill=MUTED, anchor="rm")
    l, t, right, b = 160, 259, 1510, 685
    x_lo = min(r["density_pct"] for r in data) / 1.12
    x_hi = max(r["density_pct"] for r in data) * 1.12
    y_lo = min(1000*r["min_s"] for r in data) / 1.3
    y_hi = max(1000*r["max_s"] for r in data) * 1.35
    x_at = scale(x_lo, x_hi, l, right)
    y_at = scale(y_lo, y_hi, b, t)
    for lo, hi in brackets:
        draw.rectangle((x_at(lo), t, x_at(hi), b), fill="#e7ede6")
    for value in ties:
        if value > 0:
            draw.line((x_at(value), t, x_at(value), b), fill=MUTED, width=2)
    density_ticks = range(50, 101, 10) if x_lo >= 40 else (0.1,0.2,0.5,1,2,5,10,20,50,100)
    grid(draw, (l,t,right,b), x_at, y_at,
         [x for x in density_ticks if x_lo<=x<=x_hi],
         [y for y in (0.001,0.003,0.01,0.03,0.1,0.3,1,3,10,30,100) if y_lo<=y<=y_hi])
    density_series(draw, series, brackets, x_at, y_at)
    rotated_label(image, "Median kernel runtime (ms)", 57, (b+t)//2)
    draw.text(((l+right)//2, 760), "Measured nonzero density of A (%)", font=font(25),
              fill=INK, anchor="mt")
    draw.text((l, 805), "Log axes. Dots show medians and whiskers show trial min to max. Conversion is timed separately.",
              font=font(22), fill=MUTED)
    image.save(destination)

def crossover_chart(cases, destination):
    image, draw = canvas("Where dense GEMM catches up with CSR",
                         "50 to 100% density follow-up  |  SIMD with eight workers  |  Shared linear axes",
                         1100)
    legend(draw, [(KERNELS["dense"], BLUE), (KERNELS["csr"], ORANGE)])
    draw.text((1520, 201), "Shaded band: sampled crossover bracket", font=font(23),
              fill=MUTED, anchor="rm")
    max_ms = max(1000 * r["max_s"] for _, series, _ in cases
                 for rows in series.values() for r in rows)
    step = max(1, ceil(max_ms / 6))
    ceiling = ceil(max_ms * 1.04 / step) * step
    cases = sorted(cases, key=lambda case: (-case[0][0], case[0][3] != "uniform"))
    for i, ((m, k, n, pattern), series, brackets) in enumerate(cases):
        l, t = 155 + 710 * (i % 2), 294 + 353 * (i // 2)
        right, b = l + 640, t + 255
        x_at = scale(47, 103, l, right, numeric)
        y_at = scale(0, ceiling, b, t, numeric)
        for lo, hi in brackets:
            draw.rectangle((x_at(lo), t, x_at(hi), b), fill="#e7ede6")
        grid(draw, (l, t, right, b), x_at, y_at, range(50, 101, 10),
             range(0, ceiling + 1, step), show_y=i % 2 == 0)
        draw.text((l, t-41), f"{m} x {k} x {n}  |  {pattern.title()} nonzeros",
                  font=font(27), fill=INK)
        density_series(draw, series, brackets, x_at, y_at)
    rotated_label(image, "Kernel runtime (ms)", 55, 601)
    draw.text((830, 977), "Measured nonzero density of A (%)", font=font(26),
              fill=INK, anchor="mt")
    draw.text((155, 1044), "Dots show medians. Whiskers span the observed trial range. Conversion is timed separately.",
              font=font(22), fill=MUTED)
    image.save(destination)

def scaling_chart(rows, destination):
    sample = rows[0]
    image, draw = canvas("SIMD and thread scaling",
                         f"{sample['m']} x {sample['k']} A by {sample['k']} x {sample['n']} B"
                         "   |   Each kernel uses its own scalar, one-thread baseline", 790)
    legend(draw, [("Scalar", BLUE), ("SIMD", ORANGE)])
    maxima = []
    groups = {}
    for kernel in KERNELS:
        base = next(r["median_s"] for r in rows if
                    (r["kernel"],r["mode"],r["threads"]) == (kernel,"scalar",1))
        for mode in ("scalar","simd"):
            data = sorted((r for r in rows if (r["kernel"],r["mode"]) == (kernel,mode)),
                          key=lambda r:r["threads"])
            groups[kernel,mode] = [(r["threads"],base/r["median_s"],base/r["max_s"],base/r["min_s"]) for r in data]
            maxima.extend(value for _,_,_,value in groups[kernel,mode])
    threads = sorted({r["threads"] for r in rows})
    top,bottom = 275,645
    tick = max(1,5*ceil(max(maxima)/30))
    upper = ceil(max(maxima)*1.05/tick)*tick
    y_at = scale(0,upper,bottom,top,numeric)
    for i,kernel in enumerate(KERNELS):
        left=155+710*i
        right=left+635
        x_at=scale(threads[0]-.25,threads[-1]+.25,left,right,numeric)
        grid(draw,(left,top,right,bottom),x_at,y_at,threads,list(range(0,upper+1,tick)),i==0)
        draw.text((left,238),KERNELS[kernel],font=font(29),fill=INK)
        for mode,color in (("scalar",BLUE),("simd",ORANGE)):
            dots=[(x_at(t),y_at(v)) for t,v,_,_ in groups[kernel,mode]]
            draw.line(dots,fill=color,width=5)
            for (t,v,lo,hi),xy in zip(groups[kernel,mode],dots):
                whisker(draw,xy[0],y_at(lo),y_at(hi),color)
                point(draw,xy,color)
    rotated_label(image,"Speedup (times baseline)",59,(top+bottom)//2)
    draw.text((815,721),"Worker threads",font=font(26),fill=INK,anchor="mt")
    draw.text((155,758),"Dots are median speedups; whiskers use each configuration's min and max time against the baseline median.",
              font=font(21),fill=MUTED)
    image.save(destination)

def working_set_chart(rows, cache_mib, destination):
    image, draw = canvas("Working-set sweep",
                         f"{rows[0]['threads']} threads   |   Input width K changes while M and N stay fixed",
                         835)
    legend(draw, [(KERNELS["dense"], BLUE), (KERNELS["csr"], ORANGE)])
    l,t,right,b = 155,270,1510,676
    footprints=[r["footprint_bytes"]/2**20 for r in rows]
    x_lo,x_hi=min(footprints)/1.2,max(footprints)*1.2
    gf=lambda r,key: r["flops"]/r[key]/1e9
    top_g=max(gf(r,"min_s") for r in rows)
    tick=max(1,10*ceil(top_g/70))
    y_hi=ceil(top_g*1.08/tick)*tick
    x_at,y_at = scale(x_lo,x_hi,l,right),scale(0,y_hi,b,t,numeric)
    grid(draw,(l,t,right,b),x_at,y_at,
         [x for x in (.25,.5,1,2,4,8,16,32,64,128) if x_lo<=x<=x_hi],
         list(range(0,y_hi+1,tick)))
    for size in cache_mib:
        if x_lo <= size <= x_hi:
            x=x_at(size)
            for y in range(t,b,14):
                draw.line((x,y,x,min(y+7,b)),fill=MUTED,width=2)
            draw.text((x+9,t+10),f"{size:g} MiB cache reference",font=font(21),fill=MUTED)
    for kernel,color in (("dense",BLUE),("csr",ORANGE)):
        data=sorted((row for row in rows if row["kernel"]==kernel),key=lambda row:row["footprint_bytes"])
        dots=[(x_at(r["footprint_bytes"]/2**20),y_at(r["gflops"])) for r in data]
        draw.line(dots,fill=color,width=5)
        for r,xy in zip(data,dots):
            whisker(draw,xy[0],y_at(gf(r,"max_s")),y_at(gf(r,"min_s")),color)
            point(draw,xy,color)
    rotated_label(image,"Achieved throughput (GFLOP/s)",57,(t+b)//2)
    draw.text(((l+right)//2,753),"Active matrix footprint (MiB, log scale)",font=font(25),fill=INK,anchor="mt")
    draw.text((l,799),"Footprint is for the full active arrays; cache capacities are reference points. Whiskers span min to max time.",
              font=font(21),fill=MUTED)
    image.save(destination)
