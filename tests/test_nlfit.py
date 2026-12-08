"""Non-linear fits: synthetic data with known parameters, safe formulas."""

import math
import random

import pytest

from quanta.data.nlfit import fit, parse_formula


def noisy(f, xs, sigma=0.0, seed=1):
    rnd = random.Random(seed)
    return [f(x) + rnd.gauss(0, sigma) for x in xs]


def test_gaussian_lorentzian_voigt_recover_parameters():
    xs = [20 + i * 0.02 for i in range(500)]
    ys = noisy(lambda x: 100 * math.exp(-((x - 25) ** 2) / (2 * 0.3 ** 2)) + 5, xs, 0.5)
    r = fit(xs, ys, "gaussian")
    p = {q["name"]: q for q in r["params"]}
    assert abs(p["x0"]["value"] - 25) < 0.01 and abs(abs(p["sigma"]["value"]) - 0.3) < 0.01 and r["r2"] > 0.999
    assert p["x0"]["error"] < 0.01 and abs(r["fwhm"] - 0.7064) < 0.02
    ys = noisy(lambda x: 50 * 0.2 ** 2 / ((x - 24) ** 2 + 0.2 ** 2), xs, 0.2)
    r = fit(xs, ys, "lorentzian")
    assert abs(r["fwhm"] - 0.4) < 0.01
    r = fit(xs, ys, "pseudo_voigt")
    p = {q["name"]: q["value"] for q in r["params"]}
    assert p["eta"] > 0.9 and abs(p["fwhm"] - 0.4) < 0.02


def test_physics_models():
    ts = [5 + i * 2.5 for i in range(120)]
    chi = noisy(lambda t: 1.875 / (t + 12) + 1e-4, ts, 1e-5)  # C = 1.875 emu K/mol → μ_eff = 3.87 μB (S = 3/2)
    r = fit(ts, chi, "curie_weiss")
    p = {q["name"]: q["value"] for q in r["params"]}
    assert abs(p["theta"] + 12) < 0.3 and abs(r["mu_eff_muB"] - 3.873) < 0.01
    rate = [1e3 * math.exp(-0.25 / (8.617333262e-5 * t)) for t in range(250, 500, 10)]
    r = fit(list(range(250, 500, 10)), rate, "arrhenius")
    assert abs(r["params"][1]["value"] - 0.25) < 1e-4
    xs = [i * 0.1 for i in range(100)]
    r = fit(xs, noisy(lambda x: 3 * math.exp(-x / 2.5) + 0.4, xs, 0.01), "exp_decay")
    assert abs(r["params"][1]["value"] - 2.5) < 0.05


def test_custom_formula_and_safety():
    xs = [i * 0.05 for i in range(1, 200)]
    ys = [2.0 * math.sin(1.3 * x) * math.exp(-x / 4) for x in xs]
    r = fit(xs, ys, "custom", "A*sin(w*x)*exp(-x/t)", {"A": 1, "w": 1.2, "t": 3})
    p = {q["name"]: q["value"] for q in r["params"]}
    assert abs(p["w"] - 1.3) < 1e-4 and abs(p["t"] - 4) < 1e-3 and [q["name"] for q in r["params"]] == ["A", "w", "t"]
    f, names = parse_formula("a*x^2 + b")
    assert names == ["a", "b"] and f(2.0, 1.0, 3.0) == 7.0
    for bad in ("__import__('os').system('id')", "x.__class__", "open('f')", "[x for x in a]", "a", "lambda: x", "x if a else b"):
        with pytest.raises(ValueError):
            parse_formula(bad)
    f, _ = parse_formula("a*9**9**9 + x")  # would be a gigantic integer: must fail fast instead
    with pytest.raises(OverflowError):
        f(1.0, 1.0)


def test_fit_endpoint(app, admin):
    rows = "\n".join(f"{x:.3f},{10 * math.exp(-((x - 3) ** 2) / 0.5) + 1:.6f}" for x in [i * 0.05 for i in range(120)])
    did = admin.post("/api/data", files=[("files", ("peak.csv", ("x,y\n" + rows).encode()))]).json()[0]["id"]
    r = admin.post(f"/api/data/{did}/fit-nonlinear", json={"x": 0, "y": 1, "model": "gaussian"}).json()
    assert abs(r["params"][1]["value"] - 3) < 1e-3 and len(r["curve"]) > 100
    assert len(admin.get("/api/data/fit-models").json()) >= 8
    bad = admin.post(f"/api/data/{did}/fit-nonlinear", json={"x": 0, "y": 1, "model": "custom", "formula": "os.system(1)"})
    assert bad.status_code == 422
