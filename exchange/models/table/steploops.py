# steploops.py <file.step>: each ADVANCED_FACE on a cylinder or a torus whose bound holds a seam: for every circle of the
# bound, whether the face lies to the left of the circle as the bound runs it, seen from where the face's normal points
# (ISO 10303-42: the loop anticlockwise about the face's normal). The face's side is known from its other circle.
import re, sys, math

t = open(sys.argv[1]).read()
body = t.split("DATA;")[1]
E = {}
for m in re.finditer(r"#(\d+)\s*=\s*(.*?);\s*(?=#\d+\s*=|ENDSEC)", body, re.S):
    E[int(m.group(1))] = " ".join(m.group(2).split())


def refs(i):
    return [int(r) for r in re.findall(r"#(\d+)", E[i])]


def nums(i):
    return [float(x) for x in re.findall(r"\(([^()]*)\)", E[i])[-1].split(",")]


def flag(i):
    return E[i].rstrip(") ").endswith(".T.")


def ax(i):
    r = refs(i)
    o = nums(r[0])
    z = nums(r[1])
    x = nums(r[2])
    n = math.sqrt(sum(c * c for c in z))
    z = [c / n for c in z]
    d = sum(a * b for a, b in zip(x, z))
    x = [a - d * b for a, b in zip(x, z)]
    n = math.sqrt(sum(c * c for c in x))
    x = [c / n for c in x]
    y = [z[1] * x[2] - z[2] * x[1], z[2] * x[0] - z[0] * x[2], z[0] * x[1] - z[1] * x[0]]
    return o, x, y, z


def cross(a, b):
    return [a[1] * b[2] - a[2] * b[1], a[2] * b[0] - a[0] * b[2], a[0] * b[1] - a[1] * b[0]]


def dot(a, b):
    return sum(p * q for p, q in zip(a, b))


for i in sorted(E):
    if not E[i].startswith("ADVANCED_FACE"):
        continue
    r = refs(i)
    s = r[-1]
    kind = E[s].split("(")[0]
    if kind not in ("CYLINDRICAL_SURFACE", "TOROIDAL_SURFACE"):
        continue
    so, sx, sy, sz = ax(refs(s)[0])
    same = flag(i)
    for b in r[:-1]:
        loop = refs(b)[0]
        bflag = flag(b)
        circles = []
        edges = refs(loop)
        seam = len(set(refs(e)[0] for e in edges)) < len(edges)
        for oe in edges:
            ec = refs(oe)[0]
            sense = flag(oe) == flag(ec)
            c = refs(ec)[2]
            if E[c].startswith("SURFACE_CURVE"):
                c = refs(c)[0]
            if not E[c].startswith("CIRCLE"):
                continue
            co, cx, cy, cz = ax(refs(c)[0])
            rad = float(E[c].rstrip(") ").split(",")[-1])
            circles.append((co, cx, cy, cz, rad, sense == bflag))
        if len(circles) != 2:
            print("#%d %s: %d circles, skipped" % (i, kind, len(circles)))
            continue
        out = []
        for k, (co, cx, cy, cz, rad, fwd) in enumerate(circles):
            p = [co[j] + rad * cx[j] for j in range(3)]  # the circle's point at its parameter 0
            d = cy if fwd else [-c for c in cy]  # its direction of travel there
            # the surface's normal at p
            rel = [p[j] - so[j] for j in range(3)]
            h = dot(rel, sz)
            radial = [rel[j] - h * sz[j] for j in range(3)]
            rr = math.sqrt(dot(radial, radial))
            rh = [c / rr for c in radial]
            if kind == "CYLINDRICAL_SURFACE":
                n = rh
            else:
                R = float(E[s].rstrip(") ").split(",")[-2])
                centre = [so[j] + R * rh[j] for j in range(3)]
                n = [p[j] - centre[j] for j in range(3)]
                m = math.sqrt(dot(n, n))
                n = [c / m for c in n]
            if not same:
                n = [-c for c in n]
            left = cross(n, d)
            other = circles[1 - k]
            q = [other[0][j] + other[4] * other[1][j] for j in range(3)]
            toward = [q[j] - p[j] for j in range(3)]
            out.append("left" if dot(left, toward) > 0 else "RIGHT")
        print(
            "#%d %s same_sense %s, bound %s, a seam %s: the face lies to the %s and the %s of its two circles"
            % (i, kind, ".T." if same else ".F.", ".T." if bflag else ".F.", seam, out[0], out[1])
        )
