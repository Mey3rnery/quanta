import csv
import io
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, UploadFile
from fastapi.responses import FileResponse, Response
from pydantic import BaseModel, Field
from sqlalchemy import or_, select
from sqlalchemy.orm import Session

from ..chat.api import attachment_header
from ..config import Settings
from ..core.deps import audit, current_user, get_db, get_settings
from ..core.models import User
from ..equipment.models import Equipment
from ..inventory.models import Item
from ..labs.api import is_lab_staff, lab_role
from ..labs.models import Lab, LabMembership
from ..notebook import storage
from . import analysis
from .models import Dataset
from .readers import formats, parse

router = APIRouter(prefix="/api/data", dependencies=[Depends(current_user)])


# ---------------------------------------------------------------- access


def can_see(d: Dataset, user: User) -> bool:
    return d.owner_id == user.id or user.can("admin") or (d.lab is not None and lab_role(d.lab, user) is not None)


def can_edit(d: Dataset, user: User) -> bool:
    return d.owner_id == user.id or user.can("admin") or (d.lab is not None and is_lab_staff(d.lab, user))


def _get(db: Session, did: int, user: User) -> Dataset:
    d = db.get(Dataset, did)
    if d is None or not can_see(d, user):
        raise HTTPException(404, "dataset not found")
    return d


def _out(d: Dataset, user: User, with_data: bool = False) -> dict:
    out = {
        "id": d.id, "title": d.title, "filename": d.filename, "size": d.size, "reader": d.reader, "kind": d.kind,
        "lab_id": d.lab_id, "lab_code": d.lab.code if d.lab else None,
        "owner": {"id": d.owner.id, "name": d.owner.display_name} if d.owner else None,
        "columns": [{"name": c["name"], "unit": c["unit"], "n": len(c["values"])} for c in d.columns],
        "meta": d.meta, "plot": d.plot, "error": d.error, "notes": d.notes, "tags": d.tags,
        "item_id": d.item_id, "equipment_id": d.equipment_id, "entry_id": d.entry_id,
        "measured_at": d.measured_at, "created_at": d.created_at, "can_edit": can_edit(d, user),
    }
    if with_data:
        out["data"] = [c["values"] for c in d.columns]
    return out


# ---------------------------------------------------------------- upload / list


@router.get("/formats")
def list_formats():
    return formats()


@router.post("", status_code=201)
def upload(files: list[UploadFile], lab_id: int | None = None, item_id: int | None = None, equipment_id: int | None = None,
           entry_id: int | None = None, user: User = Depends(current_user), db: Session = Depends(get_db),
           settings: Settings = Depends(get_settings)):
    """One or many files. Unknown formats are still stored (and downloadable), just without a chart."""
    if lab_id:
        lab = db.get(Lab, lab_id)
        if lab is None or not (user.can("admin") or lab_role(lab, user)):
            raise HTTPException(403, "only members of the lab can add data to it")
    if item_id and db.get(Item, item_id) is None:
        raise HTTPException(422, "sample not found")
    if equipment_id and db.get(Equipment, equipment_id) is None:
        raise HTTPException(422, "equipment not found")
    if len(files) > 50:
        raise HTTPException(413, "at most 50 files at once")
    out = []
    for f in files:
        raw = f.file.read(settings.max_upload_mb * 1024 * 1024 + 1)
        if len(raw) > settings.max_upload_mb * 1024 * 1024:
            raise HTTPException(413, f"{f.filename}: file too large")
        name = (f.filename or "dados").replace("\\", "/").rsplit("/", 1)[-1][:255]
        sha, size = storage.store(settings.attachments_dir, io.BytesIO(raw))
        d = Dataset(owner_id=user.id, lab_id=lab_id, title=name.rsplit(".", 1)[0][:300] or name, filename=name, sha256=sha,
                    size=size, item_id=item_id, equipment_id=equipment_id, entry_id=entry_id)
        try:
            p = parse(raw, name)
            d.reader, d.kind, d.meta = p.reader, p.kind, p.meta
            d.columns = [{"name": c.name, "unit": c.unit, "values": c.values} for c in p.columns]
            d.plot = {"x": p.x, "y": p.y, "log_x": False, "log_y": p.log_y}
            if p.meta.get("sample") or p.meta.get("title"):
                d.title = str(p.meta.get("sample") or p.meta.get("title"))[:300]
        except ValueError as e:
            d.error = str(e)[:300]
        db.add(d)
        db.flush()
        audit(db, user, "data.upload", d, reader=d.reader or "-")
        out.append(d)
    db.commit()
    return [_out(d, user) for d in out]


@router.get("")
def list_datasets(q: str | None = None, lab_id: int | None = None, kind: str | None = None, mine: bool = False,
                  item_id: int | None = None, equipment_id: int | None = None, user: User = Depends(current_user),
                  db: Session = Depends(get_db)):
    my_labs = select(LabMembership.lab_id).where(LabMembership.user_id == user.id)
    stmt = select(Dataset)
    if not user.can("admin"):
        stmt = stmt.where(or_(Dataset.owner_id == user.id, Dataset.lab_id.in_(my_labs)))
    if mine:
        stmt = stmt.where(Dataset.owner_id == user.id)
    if lab_id:
        stmt = stmt.where(Dataset.lab_id == lab_id)
    if kind:
        stmt = stmt.where(Dataset.kind == kind)
    if item_id:
        stmt = stmt.where(Dataset.item_id == item_id)
    if equipment_id:
        stmt = stmt.where(Dataset.equipment_id == equipment_id)
    if q:
        like = f"%{q.strip()}%"
        stmt = stmt.where(or_(Dataset.title.ilike(like), Dataset.filename.ilike(like), Dataset.notes.ilike(like)))
    return [_out(d, user) for d in db.scalars(stmt.order_by(Dataset.created_at.desc()).limit(500))]


@router.get("/{did}")
def get_dataset(did: int, user: User = Depends(current_user), db: Session = Depends(get_db)):
    return _out(_get(db, did, user), user, with_data=True)


class PatchIn(BaseModel):
    title: str | None = Field(None, min_length=1, max_length=300)
    notes: str | None = Field(None, max_length=20000)
    tags: list[str] | None = Field(None, max_length=30)
    plot: dict | None = None
    lab_id: int | None = None
    item_id: int | None = None
    equipment_id: int | None = None
    e_ref_eV: float | None = Field(None, ge=-1e4, le=1e4)  # band structures: energy zero (E_F or VBM)


@router.patch("/{did}")
def patch(did: int, data: PatchIn, user: User = Depends(current_user), db: Session = Depends(get_db)):
    d = _get(db, did, user)
    if not can_edit(d, user):
        raise HTTPException(403, "only the owner or lab staff can change it")
    fields = data.model_fields_set
    if "title" in fields and data.title:
        d.title = data.title
    if "notes" in fields:
        d.notes = data.notes or ""
    if "tags" in fields:
        d.tags = [t.strip()[:40] for t in data.tags or [] if t.strip()]
    if "plot" in fields and data.plot is not None:
        n = len(d.columns)
        x = int(data.plot.get("x", 0))
        y = [int(i) for i in data.plot.get("y", []) if 0 <= int(i) < n and int(i) != x][:8]
        if not 0 <= x < n or not y:
            raise HTTPException(422, "invalid columns for the chart")
        d.plot = {"x": x, "y": y, "log_x": bool(data.plot.get("log_x")), "log_y": bool(data.plot.get("log_y"))}
    if "lab_id" in fields:
        if data.lab_id:
            lab = db.get(Lab, data.lab_id)
            if lab is None or not (user.can("admin") or lab_role(lab, user)):
                raise HTTPException(403, "only members of the lab can share data with it")
        d.lab_id = data.lab_id
    if "e_ref_eV" in fields:
        meta = dict(d.meta or {})
        if data.e_ref_eV is None:
            meta.pop("e_ref_eV", None)
        else:
            meta["e_ref_eV"] = data.e_ref_eV
        d.meta = meta
    for k in ("item_id", "equipment_id"):
        if k in fields:
            setattr(d, k, getattr(data, k))
    db.commit()
    return _out(d, user, with_data=True)


@router.delete("/{did}", status_code=204)
def delete(did: int, user: User = Depends(current_user), db: Session = Depends(get_db)):
    d = _get(db, did, user)
    if not can_edit(d, user):
        raise HTTPException(403, "only the owner or lab staff can delete it")
    audit(db, user, "data.delete", d, filename=d.filename)
    db.delete(d)
    db.commit()


@router.get("/{did}/file")
def original(did: int, user: User = Depends(current_user), db: Session = Depends(get_db), settings: Settings = Depends(get_settings)):
    d = _get(db, did, user)
    return FileResponse(storage.path_for(settings.attachments_dir, d.sha256), media_type="application/octet-stream",
                        headers={"Content-Disposition": attachment_header(d.filename), "X-Content-Type-Options": "nosniff"})


@router.get("/{did}/export.csv")
def export_csv(did: int, user: User = Depends(current_user), db: Session = Depends(get_db)):
    """The parsed columns as a plain CSV (Origin, Excel, Python, gnuplot…), with the metadata as comments."""
    d = _get(db, did, user)
    if not d.columns:
        raise HTTPException(422, "no parsed data")
    buf = io.StringIO()
    for k, v in d.meta.items():
        buf.write(f"# {k}: {v}\n")
    w = csv.writer(buf)
    w.writerow([f"{c['name']} ({c['unit']})" if c["unit"] else c["name"] for c in d.columns])
    n = max(len(c["values"]) for c in d.columns)
    for i in range(n):
        w.writerow(["" if i >= len(c["values"]) or c["values"][i] is None else repr(c["values"][i]) for c in d.columns])
    return Response(buf.getvalue(), media_type="text/csv; charset=utf-8",
                    headers={"Content-Disposition": attachment_header(d.filename.rsplit(".", 1)[0] + ".csv")})


# ---------------------------------------------------------------- analysis


class FitIn(BaseModel):
    x: int
    y: int
    xmin: float | None = None
    xmax: float | None = None
    transform_y: Literal["none", "inverse", "log10", "ln"] = "none"  # 1/χ for Curie-Weiss, log for Arrhenius
    transform_x: Literal["none", "inverse"] = "none"


def _cols(d: Dataset, x: int, y: int) -> tuple[list, list]:
    if not (0 <= x < len(d.columns) and 0 <= y < len(d.columns)):
        raise HTTPException(422, "invalid column")
    return d.columns[x]["values"], d.columns[y]["values"]


@router.post("/{did}/fit")
def fit(did: int, data: FitIn, user: User = Depends(current_user), db: Session = Depends(get_db)):
    import math

    d = _get(db, did, user)
    xs, ys = _cols(d, data.x, data.y)
    xs, ys = analysis.clean_xy(xs, ys, data.xmin, data.xmax)
    tf = {"none": lambda v: v, "inverse": lambda v: 1 / v if v else None,
          "log10": lambda v: math.log10(v) if v > 0 else None, "ln": lambda v: math.log(v) if v > 0 else None}
    pts = [(tf[data.transform_x](x), tf[data.transform_y](y)) for x, y in zip(xs, ys)]
    pts = [(x, y) for x, y in pts if x is not None and y is not None]
    try:
        r = analysis.linear_fit([p[0] for p in pts], [p[1] for p in pts])
    except ValueError as e:
        raise HTTPException(422, str(e)) from None
    # physics shortcuts for common linearizations
    if data.transform_y == "inverse" and data.transform_x == "none" and r["slope"]:
        # Curie-Weiss: 1/χ = (T − θ)/C → C = 1/a, θ = −b/a
        r["curie_constant"] = 1 / r["slope"]
        r["curie_constant_err"] = r["slope_err"] / r["slope"] ** 2
        r["theta"] = r["x_intercept"]
        r["theta_err"] = r["x_intercept_err"]
    if data.transform_y == "ln" and data.transform_x == "inverse":
        # Arrhenius: ln y = ln A − Ea/(k T) → Ea = −a·k
        k_ev = 8.617333262e-5
        r["activation_energy_eV"] = -r["slope"] * k_ev
        r["activation_energy_err_eV"] = r["slope_err"] * k_ev
    return r


class PeaksIn(BaseModel):
    x: int
    y: int
    prominence: float | None = Field(None, ge=0)
    wavelength_A: float = Field(1.5406, gt=0)  # Cu Kα1 for the Scherrer estimate on XRD


@router.post("/{did}/peaks")
def peaks(did: int, data: PeaksIn, user: User = Depends(current_user), db: Session = Depends(get_db)):
    d = _get(db, did, user)
    xs, ys = analysis.clean_xy(*_cols(d, data.x, data.y))
    found = analysis.find_peaks(xs, ys, data.prominence)
    if d.kind == "xrd":
        import math

        for p in found:
            p["d_spacing_A"] = data.wavelength_A / (2 * math.sin(math.radians(p["x"] / 2))) if p["x"] > 0 else None
            p["scherrer_nm"] = analysis.scherrer_nm(p["x"], p["fwhm"], data.wavelength_A) if p["fwhm"] else None
    return found
