import csv
import io
import re
import zipfile
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Query, UploadFile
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
from ..tools import montecarlo
from . import analysis, electronic, fermi, images, nlfit
from .models import Dataset
from .readers import MAX_POINTS, formats, parse, parse_all
from .vendors import ANODE_WL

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
        "item_id": d.item_id, "equipment_id": d.equipment_id, "entry_id": d.entry_id, "booking_id": d.booking_id,
        "measured_at": d.measured_at, "created_at": d.created_at, "can_edit": can_edit(d, user),
    }
    if with_data:
        out["data"] = [c["values"] for c in d.columns]
        out["links"] = _links(d, user)
    return out


def _links(d: Dataset, user: User) -> dict:
    """Names of what the dataset is tied to, so the page can show them without more requests."""
    from sqlalchemy.orm import object_session

    from ..equipment.models import Booking
    from ..notebook import access
    from ..notebook.models import Entry

    db = object_session(d)
    out: dict = {}
    if d.item_id and (it := db.get(Item, d.item_id)):
        out["item"] = {"id": it.id, "label": it.name, "sub": it.code}
    if d.equipment_id and (eq := db.get(Equipment, d.equipment_id)):
        out["equipment"] = {"id": eq.id, "label": eq.name, "sub": eq.lab.code if eq.lab else ""}
    if d.booking_id and (b := db.get(Booking, d.booking_id)):
        out["booking"] = {"id": b.id, "label": f"{b.equipment.name} · {b.start:%d/%m/%Y %H:%M}", "sub": b.user.display_name}
    if d.entry_id and (e := db.get(Entry, d.entry_id)) and access.level(db, user, e):
        out["entry"] = {"id": e.id, "label": e.head.title, "sub": e.created_by.username}
    return out


def _check_links(db: Session, user: User, item_id=None, equipment_id=None, booking_id=None, entry_id=None):
    from ..equipment.models import Booking
    from ..notebook import access
    from ..notebook.models import Entry

    if entry_id and (e := db.get(Entry, entry_id)) and not access.level(db, user, e):
        raise HTTPException(422, "entrada do caderno não encontrada")
    for v, model, what in ((item_id, Item, "amostra"), (equipment_id, Equipment, "equipamento"),
                           (booking_id, Booking, "reserva"), (entry_id, Entry, "entrada do caderno")):
        if v and db.get(model, v) is None:
            raise HTTPException(422, f"{what} não encontrada" if what != "equipamento" else "equipamento não encontrado")


# ---------------------------------------------------------------- upload / list


@router.get("/formats")
def list_formats():
    return formats()


@router.get("/fit-models")
def fit_models():
    return [{"id": k, "formula": v[0], "params": v[1]} for k, v in nlfit.MODELS.items()]


def _zip_pdos(raw: bytes, limit: int) -> list[tuple[str, bytes]] | None:
    """The projwfc.x files inside a .zip (None when it holds none: the .zip is then stored as it is)."""
    try:
        z = zipfile.ZipFile(io.BytesIO(raw))
        infos = [i for i in z.infolist() if not i.is_dir() and electronic.pdos_prefix(i.filename) is not None]
        if not infos or len(infos) > 2000 or sum(i.file_size for i in infos) > 4 * limit:
            return None
        return [(i.filename.rsplit("/", 1)[-1], z.read(i)) for i in infos]
    except (zipfile.BadZipFile, OSError, RuntimeError):
        return None


def _batch_fermi(files: list[tuple[str, bytes]]) -> float | None:
    """Fermi energy (or highest occupied level) of the one scf pw.x output sent along with PDOS or band files
    (bands/nscf runs are not self-consistent: their E_F is not the reference)."""
    found = set()
    for _, raw in files:
        head = raw[:4000]
        if b"Program PWSCF" not in head:
            continue
        text = raw.decode("utf-8", "replace")
        if "End of self-consistent calculation" not in text:
            continue
        m = re.findall(r"the Fermi energy is\s+(-?[\d.]+)\s+ev", text) or \
            re.findall(r"highest occupied(?:, lowest unoccupied)? level \(ev\):\s+(-?[\d.]+)", text)
        if m:
            found.add(float(m[-1]))
    return found.pop() if len(found) == 1 else None


def _is_bands(raw: bytes, name: str) -> bool:
    return (b"Program PWSCF" in raw[:3000] and b"End of band structure calculation" in raw) or \
        (b"<modeling>" in raw[:2000] and b"listgenerated" in raw)


def _projection(praw: bytes, pname: str, bands_raw: bytes) -> dict:
    text = praw.decode("utf-8", "replace")
    if pname.rsplit("/", 1)[-1].upper().startswith("PROCAR"):
        import xml.etree.ElementTree as ET

        atoms = [rc.findall("c")[0].text.strip().title() for rc in ET.fromstring(bands_raw).iter("rc")
                 if rc.findall("c") and rc.findall("c")[0].text and rc.findall("c")[0].text.strip().isalpha()]
        return electronic.read_procar(text, atoms)
    return electronic.read_projwfc_bands(text)


def _batch_structure(files: list[tuple[str, bytes]]):
    """(alat, structure) of the first pw.x / ph.x output sent in the same upload (for phonon paths)."""
    for _, raw in files:
        if b"Program PWSCF" in raw[:4000] or b"Program PHONON" in raw[:4000]:
            alat, s = electronic._qe_structure(raw.decode("utf-8", "replace"))
            if s is not None:
                return alat, s
    return None, None


@router.post("", status_code=201)
def upload(files: list[UploadFile], lab_id: int | None = None, item_id: int | None = None, equipment_id: int | None = None,
           entry_id: int | None = None, booking_id: int | None = None, user: User = Depends(current_user), db: Session = Depends(get_db),
           settings: Settings = Depends(get_settings)):
    """One or many files. Unknown formats are still stored (and downloadable), just without a chart."""
    if lab_id:
        lab = db.get(Lab, lab_id)
        if lab is None or not (user.can("admin") or lab_role(lab, user)):
            raise HTTPException(403, "only members of the lab can add data to it")
    _check_links(db, user, item_id, equipment_id, booking_id, entry_id)
    if booking_id and not equipment_id:  # data measured in a booking: on that booking's equipment
        from ..equipment.models import Booking
        equipment_id = db.get(Booking, booking_id).equipment_id
    if len(files) > 50:
        raise HTTPException(413, "at most 50 files at once")
    limit = settings.max_upload_mb * 1024 * 1024
    batch = []
    for f in files:
        raw = f.file.read(limit + 1)
        if len(raw) > limit:
            raise HTTPException(413, f"{f.filename}: file too large")
        batch.append(((f.filename or "dados").replace("\\", "/").rsplit("/", 1)[-1][:255], raw))
    out = ingest(db, user, settings, batch, lab_id=lab_id, item_id=item_id, equipment_id=equipment_id, entry_id=entry_id,
                 booking_id=booking_id)
    db.commit()
    return [_out(d, user) for d in out]


def ingest(db: Session, user: User, settings: Settings, batch: list[tuple[str, bytes]], lab_id: int | None = None,
           item_id: int | None = None, equipment_id: int | None = None, entry_id: int | None = None,
           booking_id: int | None = None) -> list[Dataset]:
    """Files → datasets, grouping the ones that belong together (PDOS, optics, fat bands, RASPA isotherms).
    Used by the upload and by calculations run on this server. The caller commits."""
    limit = settings.max_upload_mb * 1024 * 1024
    out = []
    fermi = _batch_fermi(batch)
    structure = _batch_structure(batch)

    def add(name: str, raw: bytes, parsed=None):
        sha, size = storage.store(settings.attachments_dir, io.BytesIO(raw))
        try:
            got = parsed() if parsed else parse_all(raw, name)
            ps = got if isinstance(got, list) else [got]
            error = None
        except ValueError as e:
            ps, error = [None], str(e)[:300]
        stem = name.rsplit(".", 1)[0][:300] or name
        for p in ps:
            d = Dataset(owner_id=user.id, lab_id=lab_id, title=stem, filename=name, sha256=sha,
                        size=size, item_id=item_id, equipment_id=equipment_id, entry_id=entry_id,
                        booking_id=booking_id)
            try:
                if p is None:
                    raise ValueError(error)
                if p.reader == "qe_matdyn" and structure[1] is not None:  # q path labelled with the cell of the scf / ph.x run
                    p = electronic.read_matdyn_freq(raw.decode("utf-8", "replace"), structure[1], structure[0])
                if sum(len(c.values) for c in p.columns) > MAX_POINTS:
                    raise ValueError(f"arquivo grande demais para o gráfico (limite {MAX_POINTS} valores)")
                d.reader, d.kind, d.meta = p.reader, p.kind, dict(p.meta)
                if p.kind == "bands" and "e_ref_eV" not in p.meta and fermi is not None:
                    # metal: the bands run has no Fermi energy, the scf output sent along has it
                    d.meta.update(fermi_eV=fermi, e_ref_eV=fermi)
                    p.notes = [n for n in p.notes if "Fermi" not in n] + ["E_F tirado da saída do scf enviada junto"]
                if p.notes:
                    d.meta["read_notes"] = p.notes
                d.columns = [{"name": c.name, "unit": c.unit, "values": c.values} for c in p.columns]
                # XPS binding energy and IR wavenumber are drawn decreasing, as in every paper
                rev = p.columns[p.x].name in ("Energia de ligação", "Número de onda")
                d.plot = {"x": p.x, "y": p.y, "log_x": p.kind == "isotherm", "log_y": p.log_y, "reverse_x": rev}
                if len(ps) > 1:  # one file, several curves (XPS regions…): "file — region"
                    d.title = f"{stem} — {p.meta.get('title') or ps.index(p) + 1}"[:300]
                elif p.meta.get("sample") or p.meta.get("title"):
                    d.title = str(p.meta.get("sample") or p.meta.get("title"))[:300]
            except ValueError as e:
                d.error = str(e)[:300]
            db.add(d)
            db.flush()
            audit(db, user, "data.upload", d, reader=d.reader or "-")
            out.append(d)

    # projwfc.x writes one file per atom and orbital: files of the same calculation (dropped together or in a .zip)
    # become a single PDOS dataset, whose original is a .zip with all of them
    groups: dict[str, list[tuple[str, bytes]]] = {}
    rest, projections = [], []
    eps: dict[str, list[tuple[str, bytes]]] = {}
    isotherms: dict[str, list[tuple[str, bytes]]] = {}
    for name, raw in batch:
        if name.lower().endswith(".zip"):
            outs = montecarlo.raspa_zip_outputs(raw, limit)
            if outs:
                for n, r in outs:
                    isotherms.setdefault(montecarlo.raspa_key(r), []).append((n, r))
                continue
        if montecarlo.is_raspa_output(raw, name):
            isotherms.setdefault(montecarlo.raspa_key(raw), []).append((name, raw))
            continue
        members = _zip_pdos(raw, limit) if name.lower().endswith(".zip") else None
        if members:
            for n, r in members:
                groups.setdefault(electronic.pdos_prefix(n), []).append((n, r))
        elif electronic.pdos_prefix(name) is not None:
            groups.setdefault(electronic.pdos_prefix(name), []).append((name, raw))
        elif electronic.eps_prefix(name) is not None:
            eps.setdefault(electronic.eps_prefix(name), []).append((name, raw))
        elif electronic.is_projection(raw, name):
            projections.append((name, raw))
        else:
            rest.append((name, raw))
    for prefix, members in groups.items():
        buf = io.BytesIO()
        with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
            for n, r in members:
                z.writestr(n, r)
        add(f"{prefix or 'pdos'}.pdos.zip", buf.getvalue(), lambda m=members: electronic.merge_pdos(m, fermi))
    for prefix, members in eps.items():  # epsilon.x: epsr/epsi/eels of one calculation → one optics dataset
        if len(members) == 1:
            add(members[0][0], members[0][1], lambda m=members: electronic.merge_epsilon(m))
            continue
        buf = io.BytesIO()
        with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
            for n, r in members:
                z.writestr(n, r)
        add(f"{prefix}.optics.zip", buf.getvalue(), lambda m=members: electronic.merge_epsilon(m))
    # projections (projwfc.x output, PROCAR) go into the band structure sent with them: one dataset, fat bands
    for name, raw in rest:
        if projections and _is_bands(raw, name):
            pname, praw = projections[0]

            def with_proj(name=name, raw=raw, pname=pname, praw=praw):
                p = parse(raw, name)
                if p.kind != "bands":
                    raise ValueError("não é uma estrutura de bandas")
                return electronic.attach_projections(p, _projection(praw, pname, raw))

            buf = io.BytesIO()
            with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
                z.writestr(name, raw)
                z.writestr(pname, praw)
            projections.pop(0)
            add(name.rsplit(".", 1)[0] + ".fatbands.zip", buf.getvalue(), with_proj)
        else:
            add(name, raw)
    for pname, praw in projections:
        def alone():
            raise ValueError("projeções sem as bandas: envie junto com a saída de bandas do pw.x (ou o vasprun.xml)")
        add(pname, praw, alone)
    for key, members in isotherms.items():  # RASPA3: one output per pressure → one isotherm
        buf = io.BytesIO()
        with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
            for n, r in members:
                z.writestr(n, r)
        add(f"isoterma_{key}.raspa.zip" if len(members) > 1 else members[0][0], buf.getvalue() if len(members) > 1 else members[0][1],
            lambda m=members: montecarlo.raspa_isotherm(m))
    return out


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
    booking_id: int | None = None
    entry_id: int | None = None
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
        d.plot = {"x": x, "y": y, "log_x": bool(data.plot.get("log_x")), "log_y": bool(data.plot.get("log_y")),
                  "reverse_x": bool(data.plot.get("reverse_x"))}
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
    links = {k: getattr(data, k) for k in ("item_id", "equipment_id", "booking_id", "entry_id") if k in fields}
    _check_links(db, user, **links)
    for k, v in links.items():
        setattr(d, k, v)
    if links.get("booking_id") and "equipment_id" not in links:
        from ..equipment.models import Booking
        d.equipment_id = db.get(Booking, links["booking_id"]).equipment_id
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
    wavelength_A: float | None = Field(None, gt=0)  # Scherrer on XRD: from the file (anode), else Cu Kα1


def vendors_anode(meta) -> float | None:
    """Kα1 wavelength of the anode named in the file (Cu, Co, Mo…)."""
    a = str((meta or {}).get("anode", "")).strip().title()
    return ANODE_WL.get(a)


@router.post("/{did}/peaks")
def peaks(did: int, data: PeaksIn, user: User = Depends(current_user), db: Session = Depends(get_db)):
    d = _get(db, did, user)
    wl = data.wavelength_A or (d.meta or {}).get("wavelength_A") or vendors_anode(d.meta) or 1.5406
    xs, ys = analysis.clean_xy(*_cols(d, data.x, data.y))
    found = analysis.find_peaks(xs, ys, data.prominence)
    if d.kind == "xrd":
        import math

        for p in found:
            p["d_spacing_A"] = data.wavelength_A / (2 * math.sin(math.radians(p["x"] / 2))) if p["x"] > 0 else None
            p["scherrer_nm"] = analysis.scherrer_nm(p["x"], p["fwhm"], wl) if p["fwhm"] else None
    return found


@router.get("/{did}/effective-mass")
def effective_mass(did: int, user: User = Depends(current_user), db: Session = Depends(get_db)):
    d = _get(db, did, user)
    m = d.meta or {}
    if d.kind != "bands":
        raise HTTPException(422, "só para estruturas de bandas")
    if m.get("spins") != 1 or "vbm_eV" not in m:
        raise HTTPException(422, "a massa efetiva precisa de um semicondutor ou isolante sem spin (com gap)")
    x = d.columns[0]["values"]
    bands = [c["values"] for c in d.columns[1:1 + int(m.get("bands", 0)) * int(m.get("spins", 1))]]
    return electronic.effective_masses(x, bands, m.get("kpath_labels", []), m["vbm_eV"], m["cbm_eV"])


@router.get("/{did}/image")
def image_pixels(did: int, frame: int = 0, max_side: int = Query(1024, ge=16, le=4096), user: User = Depends(current_user),
                 db: Session = Depends(get_db), settings: Settings = Depends(get_settings)):
    """Pixels of an image dataset, block-averaged to max_side: float32 little-endian, row-major (size in headers)."""
    d = _get(db, did, user)
    if d.kind != "image":
        raise HTTPException(422, "só para imagens")
    raw = storage.path_for(settings.attachments_dir, d.sha256).read_bytes()
    meta = d.meta or {}
    img = images.open_image(raw, d.filename, n=int(meta.get("image_source", 0) or 0), key=d.sha256,
                            own=meta.get("image_reader") == "own")
    if img is None:
        raise HTTPException(422, "não consegui abrir a imagem de novo")
    if not 0 <= frame < img.frames:
        raise HTTPException(422, f"quadro {frame} fora da pilha (0–{img.frames - 1})")
    w, h, px = images.downsample(img, frame, max_side)
    body = px.astype("<f4").tobytes() if not img.rgb else px.tobytes()
    return Response(body, media_type="application/octet-stream",
                    headers={"X-Width": str(w), "X-Height": str(h), "X-Scale": str(img.width / w),
                             "X-Channels": "3" if img.rgb else "1",
                             "Access-Control-Expose-Headers": "X-Width, X-Height, X-Scale, X-Channels"})


@router.get("/{did}/volume")
def volume(did: int, user: User = Depends(current_user), db: Session = Depends(get_db), settings: Settings = Depends(get_settings)):
    """Charge density / potential as one normalised .cube (grid reduced) for the 3D view in the browser."""
    from fastapi.responses import PlainTextResponse

    from . import density

    d = _get(db, did, user)
    if d.kind != "density":
        raise HTTPException(422, "só para densidades e potenciais (.cube, CHGCAR, LOCPOT…)")
    v = density.load(storage.path_for(settings.attachments_dir, d.sha256).read_bytes(), d.filename)
    return PlainTextResponse(density.to_cube(v))


@router.get("/{did}/fermi-surface")
def fermi_surface(did: int, level: float | None = None, user: User = Depends(current_user), db: Session = Depends(get_db),
                  settings: Settings = Depends(get_settings)):
    """Triangles of the Fermi surface of every band that crosses E_F (or the given level), inside the first zone."""
    d = _get(db, did, user)
    if d.kind != "fermi_surface":
        raise HTTPException(422, "só para grades de bandas (.bxsf)")
    g = fermi.read_bxsf(storage.path_for(settings.attachments_dir, d.sha256).read_text("utf-8", "replace"))
    e = g["fermi"] if level is None else level
    if e is None:
        raise HTTPException(422, "informe a energia (o arquivo não traz E_F)")
    out = {"level": e, "bz": fermi.zone(g["span"]), "surfaces": {}}
    for b, vals in g["bands"]:
        if min(vals) < e < max(vals):
            out["surfaces"][str(b)] = fermi.surface(g, b, e)
    return out


@router.get("/{did}/structure")
def final_structure(did: int, fmt: Literal["poscar", "cif", "xyz"] = "poscar", download: bool = True,
                    user: User = Depends(current_user), db: Session = Depends(get_db)):
    """The relaxed structure of a relax / vc-relax output, ready for the next calculation."""
    from ..tools.dft import poscar
    from ..tools.structure import Structure, to_cif, to_xyz

    d = _get(db, did, user)
    fs = (d.meta or {}).get("final_structure")
    if not fs:
        raise HTTPException(404, "este arquivo não tem estrutura final")
    s = Structure(fs["cell"], fs["species"], fs["frac"], name=f"{d.title} (relaxada)")
    text = {"poscar": poscar, "cif": to_cif, "xyz": to_xyz}[fmt](s)
    name = {"poscar": "POSCAR", "cif": f"{d.title}.cif", "xyz": f"{d.title}.xyz"}[fmt]
    headers = {"Content-Disposition": attachment_header(name)} if download else {}
    return Response(text, media_type="text/plain; charset=utf-8", headers=headers)


class NlFitIn(BaseModel):
    x: int
    y: int
    model: Literal["gaussian", "lorentzian", "pseudo_voigt", "exp_decay", "power", "curie_weiss", "arrhenius", "bloch", "custom"]
    formula: str = Field("", max_length=500)
    start: dict[str, float] = {}
    xmin: float | None = None
    xmax: float | None = None


@router.post("/{did}/fit-nonlinear")
def fit_nonlinear(did: int, data: NlFitIn, user: User = Depends(current_user), db: Session = Depends(get_db)):
    d = _get(db, did, user)
    xs, ys = analysis.clean_xy(*_cols(d, data.x, data.y), data.xmin, data.xmax)
    if len(xs) > 20000:  # keep the fit fast: every k-th point
        k = len(xs) // 20000 + 1
        xs, ys = xs[::k], ys[::k]
    try:
        return nlfit.fit(xs, ys, data.model, data.formula, data.start)
    except ValueError as e:
        raise HTTPException(422, str(e)) from None

