"""Non-linear least squares (Levenberg–Marquardt, pure Python) with ready-made physics models and user formulas.

Each model guesses its starting values from the data, so a fit runs with one click. A custom formula is an
expression in x (e.g. `a*exp(-x/b) + c`): every other name is a parameter; it is parsed with `ast` and only
arithmetic, numbers and a whitelist of math functions are accepted (no attribute access, no calls to anything else).
"""

import ast
import math
from collections.abc import Callable

KB_EV = 8.617333262e-5


# ---------------------------------------------------------------- safe formulas

FUNCS = {"exp": math.exp, "log": math.log, "ln": math.log, "log10": math.log10, "sqrt": math.sqrt, "sin": math.sin,
         "cos": math.cos, "tan": math.tan, "atan": math.atan, "tanh": math.tanh, "cosh": math.cosh, "sinh": math.sinh,
         "abs": abs, "erf": math.erf}
CONSTS = {"pi": math.pi, "kB": KB_EV, "e": math.e}
_OPS = (ast.Add, ast.Sub, ast.Mult, ast.Div, ast.Pow, ast.USub, ast.UAdd)


def parse_formula(text: str) -> tuple[Callable, list[str]]:
    text = text.replace("^", "**").strip()
    if not text or len(text) > 500:
        raise ValueError("fórmula vazia ou longa demais")
    try:
        tree = ast.parse(text, mode="eval")
    except SyntaxError:
        raise ValueError("fórmula com erro de sintaxe") from None
    params: list[str] = []
    for node in ast.walk(tree):
        if isinstance(node, (ast.Expression, ast.Load)) or isinstance(node, _OPS):
            continue
        if isinstance(node, ast.BinOp | ast.UnaryOp):
            if not isinstance(node.op, _OPS):
                raise ValueError("operador não permitido")
            continue
        if isinstance(node, ast.Constant) and isinstance(node.value, int | float):
            continue
        if isinstance(node, ast.Call):
            if not (isinstance(node.func, ast.Name) and node.func.id in FUNCS) or node.keywords:
                raise ValueError(f"função não permitida (use {', '.join(sorted(FUNCS))})")
            continue
        if isinstance(node, ast.Name):
            if node.id in FUNCS or node.id in CONSTS or node.id == "x":
                continue
            if not node.id.isidentifier() or node.id.startswith("_"):
                raise ValueError(f"nome inválido: {node.id}")
            if node.id not in params:
                params.append(node.id)
            continue
        raise ValueError("só números, x, parâmetros, + − × ÷ ^ e funções matemáticas")
    # in the order they are written, not the order ast.walk visits them
    first = {}
    for n in ast.walk(tree):
        if isinstance(n, ast.Name) and n.id in params:
            first[n.id] = min(first.get(n.id, 10 ** 9), n.col_offset)
    params.sort(key=lambda nm: first[nm])
    if "x" not in {n.id for n in ast.walk(tree) if isinstance(n, ast.Name)}:
        raise ValueError("a fórmula precisa usar x")
    if not params:
        raise ValueError("a fórmula precisa de pelo menos um parâmetro (ex.: a*x + b)")
    # integer constants become floats: 9**9**9 then overflows at once instead of building a gigantic integer
    for node in ast.walk(tree):
        if isinstance(node, ast.Constant) and isinstance(node.value, int):
            node.value = float(node.value)
    code = compile(tree, "<formula>", "eval")
    env = {"__builtins__": {}, **FUNCS, **CONSTS}

    def f(x, *p):
        return eval(code, env, {"x": x, **dict(zip(params, p))})  # noqa: S307 (validated AST, no builtins)

    return f, params


# ---------------------------------------------------------------- built-in models


def _peak_guess(xs, ys):
    base = min(ys)
    i = max(range(len(ys)), key=lambda k: ys[k])
    half = base + (ys[i] - base) / 2
    above = [x for x, y in zip(xs, ys) if y >= half]
    width = (max(above) - min(above)) or (max(xs) - min(xs)) / 10
    return ys[i] - base, xs[i], width, base


def _g_gauss(xs, ys):
    a, x0, w, c = _peak_guess(xs, ys)
    return [a, x0, w / 2.3548, c]


def _g_lor(xs, ys):
    a, x0, w, c = _peak_guess(xs, ys)
    return [a, x0, w / 2, c]


def _g_voigt(xs, ys):
    a, x0, w, c = _peak_guess(xs, ys)
    return [a, x0, w, 0.5, c]


def _g_exp(xs, ys):
    c = ys[-1] if xs[-1] > xs[0] else ys[0]
    return [ys[0] - c or 1, (max(xs) - min(xs)) / 3 or 1, c]


def _g_power(xs, ys):
    pts = [(math.log(x), math.log(y)) for x, y in zip(xs, ys) if x > 0 and y > 0]
    if len(pts) < 2:
        return [1, 1]
    n = (pts[-1][1] - pts[0][1]) / (pts[-1][0] - pts[0][0] or 1)
    return [math.exp(pts[0][1] - n * pts[0][0]), n]


def _g_cw(xs, ys):
    pts = [(x, 1 / y) for x, y in zip(xs, ys) if y]
    hi = sorted(pts)[len(pts) // 2:]
    if len(hi) >= 2 and hi[-1][0] != hi[0][0]:
        a = (hi[-1][1] - hi[0][1]) / (hi[-1][0] - hi[0][0])
        b = hi[0][1] - a * hi[0][0]
        if a:
            return [1 / a, -b / a, 0.0]
    return [1, 0, 0]


def _g_arr(xs, ys):
    pts = [(1 / x, math.log(y)) for x, y in zip(xs, ys) if x > 0 and y > 0]
    if len(pts) >= 2 and pts[-1][0] != pts[0][0]:
        s = (pts[-1][1] - pts[0][1]) / (pts[-1][0] - pts[0][0])
        return [math.exp(pts[0][1] - s * pts[0][0]), -s * KB_EV]
    return [1, 0.1]


def _g_bloch(xs, ys):
    return [max(ys), 1e-5, 1.5]


def _voigt(x, a, x0, w, eta, c):
    g = math.exp(-4 * math.log(2) * ((x - x0) / w) ** 2)
    lo = 1 / (1 + 4 * ((x - x0) / w) ** 2)
    return a * (eta * lo + (1 - eta) * g) + c


MODELS = {
    "gaussian": ("A·exp(−(x−x₀)²/2σ²) + c", ["A", "x0", "sigma", "c"],
                 lambda x, a, x0, s, c: a * math.exp(-((x - x0) ** 2) / (2 * s * s)) + c, _g_gauss),
    "lorentzian": ("A·γ²/((x−x₀)²+γ²) + c", ["A", "x0", "gamma", "c"],
                   lambda x, a, x0, g, c: a * g * g / ((x - x0) ** 2 + g * g) + c, _g_lor),
    "pseudo_voigt": ("A·[η·L + (1−η)·G] + c (mesma FWHM)", ["A", "x0", "fwhm", "eta", "c"], _voigt, _g_voigt),
    "exp_decay": ("A·exp(−x/τ) + c", ["A", "tau", "c"], lambda x, a, t, c: a * math.exp(-x / t) + c, _g_exp),
    "power": ("A·xⁿ", ["A", "n"], lambda x, a, n: a * x ** n, _g_power),
    "curie_weiss": ("C/(T−θ) + χ₀", ["C", "theta", "chi0"], lambda x, c, th, c0: c / (x - th) + c0, _g_cw),
    "arrhenius": ("A·exp(−Eₐ/k_BT)", ["A", "Ea_eV"], lambda x, a, ea: a * math.exp(-ea / (KB_EV * x)), _g_arr),
    "bloch": ("M₀·(1 − B·T^p)  (Bloch: p = 3/2)", ["M0", "B", "p"], lambda x, m0, b, p: m0 * (1 - b * x ** p), _g_bloch),
}


# ---------------------------------------------------------------- Levenberg–Marquardt


def _solve(a, b):
    n = len(b)
    m = [row[:] + [b[i]] for i, row in enumerate(a)]
    for c in range(n):
        p = max(range(c, n), key=lambda r: abs(m[r][c]))
        if abs(m[p][c]) < 1e-300:
            raise ZeroDivisionError
        m[c], m[p] = m[p], m[c]
        for r in range(n):
            if r != c:
                f = m[r][c] / m[c][c]
                m[r] = [x - f * y for x, y in zip(m[r], m[c])]
    return [m[i][n] / m[i][i] for i in range(n)]


def _inverse(a):
    n = len(a)
    cols = []
    for j in range(n):
        e = [1.0 if i == j else 0.0 for i in range(n)]
        cols.append(_solve(a, e))
    return [[cols[j][i] for j in range(n)] for i in range(n)]


def levenberg_marquardt(f, xs, ys, p0, max_iter=200):
    p = [float(v) for v in p0]
    n, k = len(xs), len(p)

    def resid(pp):
        try:
            r = [y - f(x, *pp) for x, y in zip(xs, ys)]
        except (ValueError, ZeroDivisionError, OverflowError, TypeError):
            return None
        return r if all(math.isfinite(v) for v in r) else None

    r = resid(p)
    if r is None:
        raise ValueError("o modelo não pode ser calculado com os valores iniciais: ajuste-os")
    cost = sum(v * v for v in r)
    lam = 1e-3
    for _ in range(max_iter):
        jac = []
        for j in range(k):
            h = 1e-7 * max(abs(p[j]), 1e-8) + 1e-12
            q = p[:]
            q[j] += h
            rq = resid(q)
            if rq is None:
                q[j] = p[j] - h
                rq = resid(q)
                h = -h
            if rq is None:
                raise ValueError("o modelo diverge perto dos valores atuais")
            jac.append([(a - b) / h for a, b in zip(r, rq)])  # ∂f/∂p_j (r = y − f)
        jtj = [[sum(jac[a][i] * jac[b][i] for i in range(n)) for b in range(k)] for a in range(k)]
        jtr = [sum(jac[a][i] * r[i] for i in range(n)) for a in range(k)]
        improved = False
        for _ in range(30):
            m = [[jtj[a][b] * (1 + lam if a == b else 1) for b in range(k)] for a in range(k)]
            try:
                step = _solve(m, jtr)
            except ZeroDivisionError:
                lam *= 10
                continue
            q = [a + b for a, b in zip(p, step)]
            rq = resid(q)
            cq = sum(v * v for v in rq) if rq is not None else math.inf
            if cq < cost:
                done = abs(cost - cq) <= 1e-12 * max(cost, 1e-300) or max(abs(s) / (abs(a) + 1e-12) for s, a in zip(step, p)) < 1e-10
                p, r, cost, lam = q, rq, cq, max(lam / 10, 1e-12)
                improved = True
                break
            lam *= 10
        if not improved or done:
            break
    # covariance from the last Jacobian
    jac = []
    for j in range(k):
        h = 1e-7 * max(abs(p[j]), 1e-8) + 1e-12
        q = p[:]
        q[j] += h
        rq = resid(q) or r
        jac.append([(a - b) / h for a, b in zip(r, rq)])
    jtj = [[sum(jac[a][i] * jac[b][i] for i in range(n)) for b in range(k)] for a in range(k)]
    dof = max(n - k, 1)
    try:
        cov = _inverse(jtj)
        errs = [math.sqrt(abs(cov[i][i]) * cost / dof) for i in range(k)]
    except ZeroDivisionError:
        errs = [None] * k
    return p, errs, cost


def fit(xs: list[float], ys: list[float], model: str, formula: str = "", start: dict | None = None) -> dict:
    if len(xs) < 3:
        raise ValueError("pontos de menos para ajustar")
    if model == "custom":
        f, names = parse_formula(formula)
        p0 = [1.0] * len(names)
        label = formula
    elif model in MODELS:
        label, names, f, guess = MODELS[model]
        p0 = guess(xs, ys)
    else:
        raise ValueError("modelo desconhecido")
    if len(xs) <= len(names):
        raise ValueError(f"o modelo tem {len(names)} parâmetros: são necessários mais pontos")
    for i, nm in enumerate(names):
        if start and isinstance(start.get(nm), int | float):
            p0[i] = float(start[nm])
    p, errs, cost = levenberg_marquardt(f, xs, ys, p0)
    mean = sum(ys) / len(ys)
    sst = sum((y - mean) ** 2 for y in ys)
    lo, hi = min(xs), max(xs)
    curve = []
    for i in range(301):
        x = lo + (hi - lo) * i / 300
        try:
            y = f(x, *p)
            if math.isfinite(y):
                curve.append([x, y])
        except (ValueError, ZeroDivisionError, OverflowError):
            pass
    out = {"model": model, "formula": label, "params": [{"name": nm, "value": v, "error": e} for nm, v, e in zip(names, p, errs)],
           "r2": 1 - cost / sst if sst else None, "rms": math.sqrt(cost / len(xs)), "n": len(xs), "curve": curve}
    pd = dict(zip(names, p))
    if model in ("gaussian",):
        out["fwhm"] = 2.3548 * abs(pd["sigma"])
    if model == "lorentzian":
        out["fwhm"] = 2 * abs(pd["gamma"])
    if model == "curie_weiss":
        out["mu_eff_muB"] = math.sqrt(8 * pd["C"]) if pd["C"] > 0 else None  # C in emu·K/mol (cgs)
    return out
