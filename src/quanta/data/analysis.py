"""Small, dependable analysis: least-squares line with uncertainties, peak finding, Scherrer size."""

import math


def clean_xy(xs: list, ys: list, xmin: float | None = None, xmax: float | None = None) -> tuple[list[float], list[float]]:
    pts = [(x, y) for x, y in zip(xs, ys) if x is not None and y is not None and math.isfinite(x) and math.isfinite(y)
           and (xmin is None or x >= xmin) and (xmax is None or x <= xmax)]
    return [p[0] for p in pts], [p[1] for p in pts]


def linear_fit(xs: list[float], ys: list[float]) -> dict:
    """y = a·x + b by ordinary least squares, with standard errors from the residuals and R²."""
    n = len(xs)
    if n < 3:
        raise ValueError("são necessários pelo menos 3 pontos no intervalo")
    mx, my = sum(xs) / n, sum(ys) / n
    sxx = sum((x - mx) ** 2 for x in xs)
    if sxx == 0:
        raise ValueError("todos os x são iguais")
    sxy = sum((x - mx) * (y - my) for x, y in zip(xs, ys))
    a = sxy / sxx
    b = my - a * mx
    res = [y - (a * x + b) for x, y in zip(xs, ys)]
    ss_res = sum(r * r for r in res)
    ss_tot = sum((y - my) ** 2 for y in ys)
    s2 = ss_res / (n - 2)
    sa = math.sqrt(s2 / sxx)
    sb = math.sqrt(s2 * (1 / n + mx * mx / sxx))
    return {"slope": a, "slope_err": sa, "intercept": b, "intercept_err": sb,
            "r2": 1 - ss_res / ss_tot if ss_tot else 1.0, "n": n,
            "x_intercept": -b / a if a else None,
            "x_intercept_err": abs(b / a) * math.hypot(sa / a, sb / b) if a and b else None}


def find_peaks(xs: list[float], ys: list[float], prominence: float | None = None, max_peaks: int = 30) -> list[dict]:
    """Local maxima above a prominence threshold (default: 5 % of the data range), with FWHM by linear interpolation."""
    n = len(ys)
    if n < 5:
        return []
    lo, hi = min(ys), max(ys)
    prom_min = prominence if prominence is not None else 0.05 * (hi - lo)
    peaks = []
    for i in range(1, n - 1):
        if not (ys[i] > ys[i - 1] and ys[i] >= ys[i + 1]):
            continue
        # prominence: height above the higher of the two minima before reaching a taller point
        left_min = ys[i]
        j = i - 1
        while j >= 0 and ys[j] <= ys[i]:
            left_min = min(left_min, ys[j])
            j -= 1
        right_min = ys[i]
        k = i + 1
        while k < n and ys[k] <= ys[i]:
            right_min = min(right_min, ys[k])
            k += 1
        prom = ys[i] - max(left_min, right_min)
        if prom < prom_min:
            continue
        half = ys[i] - prom / 2
        xl = _cross(xs, ys, i, half, -1)
        xr = _cross(xs, ys, i, half, +1)
        peaks.append({"x": xs[i], "y": ys[i], "prominence": prom,
                      "fwhm": (xr - xl) if xl is not None and xr is not None else None})
    # noise splits one peak into twin maxima: keep the most prominent of any group closer than its half width
    peaks.sort(key=lambda p: -p["prominence"])
    kept: list[dict] = []
    step = abs(xs[-1] - xs[0]) / max(1, n - 1)
    for p in peaks:
        if all(abs(p["x"] - k["x"]) > max((k["fwhm"] or 0) / 2, 3 * step) for k in kept):
            kept.append(p)
    return sorted(kept[:max_peaks], key=lambda p: p["x"])


def _cross(xs, ys, i, level, step):
    j = i
    while 0 <= j + step < len(ys) and ys[j + step] > level:
        j += step
    k = j + step
    if not 0 <= k < len(ys):
        return None
    y1, y2 = ys[j], ys[k]
    if y1 == y2:
        return xs[j]
    return xs[j] + (level - y1) * (xs[k] - xs[j]) / (y2 - y1)


def scherrer_nm(two_theta_deg: float, fwhm_deg: float, wavelength_A: float = 1.5406, k: float = 0.9) -> float | None:
    """Crystallite size D = Kλ / (β cos θ), β = FWHM in radians (no instrumental correction)."""
    beta = math.radians(fwhm_deg)
    theta = math.radians(two_theta_deg / 2)
    if beta <= 0 or math.cos(theta) <= 0:
        return None
    return k * wavelength_A / (beta * math.cos(theta)) / 10
