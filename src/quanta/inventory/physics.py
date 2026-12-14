"""Physics-specific inventory: radioactive sources (decay), materials, software licenses."""

from datetime import date

YEAR = 365.25 * 86400  # Julian year, the convention of nuclear data tables
UNIT_S = {"s": 1, "min": 60, "h": 3600, "d": 86400, "y": YEAR}
ACTIVITY_BQ = {"Bq": 1, "kBq": 1e3, "MBq": 1e6, "GBq": 1e9, "µCi": 3.7e4, "mCi": 3.7e7, "Ci": 3.7e10}

# half-lives of sources common in physics labs (NNDC / DDEP values)
ISOTOPES: dict[str, tuple[float, str]] = {
    "H-3": (12.32, "y"), "C-14": (5700, "y"), "Na-22": (2.6018, "y"), "Mn-54": (312.20, "d"),
    "Fe-55": (2.747, "y"), "Co-57": (271.74, "d"), "Co-60": (5.2714, "y"), "Ni-63": (101.2, "y"),
    "Ge-68": (270.95, "d"), "Kr-85": (10.739, "y"), "Sr-90": (28.79, "y"), "Cd-109": (461.4, "d"),
    "Ba-133": (10.551, "y"), "Cs-137": (30.08, "y"), "Eu-152": (13.517, "y"), "Bi-207": (31.55, "y"),
    "Po-210": (138.376, "d"), "Ra-226": (1600, "y"), "Th-232": (1.405e10, "y"), "U-235": (7.04e8, "y"),
    "U-238": (4.468e9, "y"), "Pu-239": (24110, "y"), "Am-241": (432.6, "y"), "Cf-252": (2.645, "y"),
    "Sm-151": (90, "y"), "Gd-153": (240.4, "d"), "I-125": (59.49, "d"), "Tl-204": (3.78, "y"),
}


def half_life_seconds(extra: dict) -> float | None:
    v, unit = extra.get("half_life"), extra.get("half_life_unit", "y")
    if v is None and extra.get("isotope") in ISOTOPES:
        v, unit = ISOTOPES[extra["isotope"]]
    if not v or unit not in UNIT_S:
        return None
    return float(v) * UNIT_S[unit]


def current_activity(extra: dict, today: date | None = None) -> dict | None:
    """A(t) = A0 · 2^(−t/T½) from the reference activity and date on the certificate."""
    a0, unit, ref = extra.get("activity"), extra.get("activity_unit", "kBq"), extra.get("activity_date")
    t_half = half_life_seconds(extra)
    if a0 is None or not ref or not t_half or unit not in ACTIVITY_BQ:
        return None
    ref_d = date.fromisoformat(str(ref)[:10])
    elapsed = ((today or date.today()) - ref_d).days * 86400
    factor = 2 ** (-elapsed / t_half)
    bq = float(a0) * ACTIVITY_BQ[unit] * factor
    return {"bq": bq, "value": float(a0) * factor, "unit": unit, "fraction": factor, "half_life_s": t_half}


def validate_extra(kind: str, extra: dict) -> dict:
    """Keep only known keys for the kind and check their types."""
    allowed = {
        "radioactive": {"isotope": str, "activity": (int, float), "activity_unit": str, "activity_date": str,
                        "half_life": (int, float), "half_life_unit": str, "sealed": bool, "license": str,
                        "leak_test_due": str, "serial": str},
        "material": {"composition": str, "form": str, "dimensions": str, "orientation": str, "mass_g": (int, float)},
        "sample": {"step": str, "step_details": str, "step_date": str},  # what made it from its origin (samples.py)
        "waste": {"capacity": (int, float), "closed": bool},
        "software": {"version": str, "seats": int, "license_server": str, "holders": str, "url": str},
    }.get(kind, {})
    out = {}
    for k, v in (extra or {}).items():
        if k in allowed and v not in (None, ""):
            if not isinstance(v, allowed[k]) or isinstance(v, bool) and allowed[k] is not bool:
                raise ValueError(f"{k}: wrong type")
            out[k] = v
    if out.get("step_date"):
        date.fromisoformat(out["step_date"])
    if kind == "radioactive":
        if out.get("activity_unit", "kBq") not in ACTIVITY_BQ:
            raise ValueError("activity_unit must be one of " + ", ".join(ACTIVITY_BQ))
        if out.get("half_life_unit", "y") not in UNIT_S:
            raise ValueError("half_life_unit must be one of " + ", ".join(UNIT_S))
        for k in ("activity_date", "leak_test_due"):
            if k in out:
                date.fromisoformat(out[k][:10])
    return out
