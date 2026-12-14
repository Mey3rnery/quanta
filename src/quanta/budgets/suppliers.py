"""Who sells: the register of suppliers, shared by the laboratories of this server."""

import re
from typing import Annotated

import httpx
from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, StringConstraints, field_validator
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from ..core.deps import audit, current_user, get_db, require
from ..core.models import User
from . import calc
from .models import QuoteRequest, Supplier, SupplierStar

router = APIRouter(prefix="/api/suppliers", dependencies=[Depends(current_user)])
writer = require("member")
CNPJ_API = "https://brasilapi.com.br/api/cnpj/v1/"  # open data of the Receita Federal; only the number goes


def _s(n: int):
    return Annotated[str, StringConstraints(strip_whitespace=True, max_length=n)]


class SupplierIn(BaseModel):
    name: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=200)]
    cnpj: _s(20) = ""
    contact: _s(200) = ""
    email: _s(254) = ""
    phone: _s(60) = ""
    site: _s(300) = ""
    address: _s(300) = ""
    sells: _s(2000) = ""
    notes: _s(3000) = ""

    @field_validator("cnpj")
    @classmethod
    def _cnpj(cls, v: str) -> str:
        v = re.sub(r"[^0-9A-Za-z]", "", v).upper()
        if v and not calc.cnpj_valid(v):
            raise ValueError("CNPJ ou CPF inválido: confira os números")
        return v

    @field_validator("email")
    @classmethod
    def _email(cls, v: str) -> str:
        if v and not re.fullmatch(r"[^@\s,;<>\"]+@[^@\s,;<>\"]+\.[^@\s,;<>\"]+", v):
            raise ValueError("e-mail inválido")
        return v

    @field_validator("site")
    @classmethod
    def _site(cls, v: str) -> str:
        if not v:
            return v
        v = v if re.match(r"https?://", v, re.I) else "https://" + v
        if re.search(r"\s", v):
            raise ValueError("endereço do site inválido")
        return v


def supplier_or_404(db: Session, sid: int) -> Supplier:
    s = db.get(Supplier, sid)
    if s is None:
        raise HTTPException(404, "fornecedor não encontrado")
    return s


def _same(db: Session, data: SupplierIn, but: int | None = None) -> None:
    if data.cnpj and (o := db.scalar(select(Supplier).where(Supplier.cnpj == data.cnpj, Supplier.id != (but or 0), Supplier.archived.is_(False)))):
        raise HTTPException(409, f"este CNPJ já está cadastrado: {o.name}")


@router.get("")
def suppliers(user: User = Depends(current_user), db: Session = Depends(get_db)):
    stars = set(db.scalars(select(SupplierStar.supplier_id).where(SupplierStar.user_id == user.id)))
    asked: dict[int, dict[str, int]] = {}
    for sid, state, n in db.execute(select(QuoteRequest.supplier_id, QuoteRequest.state, func.count()).where(QuoteRequest.supplier_id.is_not(None)).group_by(QuoteRequest.supplier_id, QuoteRequest.state)):
        asked.setdefault(sid, {})[state] = n
    rows = [{**{k: getattr(s, k) for k in ("id", *SupplierIn.model_fields)}, "star": s.id in stars, "asked": sum(asked.get(s.id, {}).values()), "answered": asked.get(s.id, {}).get("answered", 0)}
            for s in db.scalars(select(Supplier).where(Supplier.archived.is_(False)))]
    return sorted(rows, key=lambda r: (not r["star"], r["name"].lower()))


@router.get("/cnpj/{number}")
def look_up(number: str):
    """Name and address of a company by its CNPJ, to fill in the form."""
    n = re.sub(r"\D", "", number)
    if len(n) != 14 or not calc.cnpj_valid(n):
        raise HTTPException(422, "CNPJ inválido: confira os números")
    try:
        r = httpx.get(CNPJ_API + n, timeout=15, follow_redirects=True, headers={"User-Agent": "Mozilla/5.0"})
        if r.status_code == 404:
            raise HTTPException(404, "a Receita não tem esse CNPJ")
        r.raise_for_status()
        d = r.json()
    except (httpx.HTTPError, ValueError) as e:
        raise HTTPException(503, "a consulta de CNPJ não respondeu. Preencha à mão ou tente daqui a pouco") from e

    def g(k: str) -> str:
        return str(d.get(k) or "").strip()
    phone = re.sub(r"\D", "", g("ddd_telefone_1"))
    street = " ".join(x for x in (g("descricao_tipo_de_logradouro"), g("logradouro")) if x)
    cep = g("cep")
    place = ", ".join(x for x in (street.title(), g("numero"), g("complemento").title(), g("bairro").title(), f"{g('municipio').title()} – {g('uf')}", f"CEP {cep[:5]}-{cep[5:]}" if len(cep) == 8 else "") if x)
    return {"name": g("nome_fantasia") or g("razao_social"), "legal_name": g("razao_social"), "address": place, "phone": f"({phone[:2]}) {phone[2:-4]}-{phone[-4:]}" if len(phone) > 9 else "",
            "email": g("email").lower(), "status": g("descricao_situacao_cadastral"), "sells": g("cnae_fiscal_descricao")}


@router.post("", status_code=201)
def create(data: SupplierIn, user: User = Depends(writer), db: Session = Depends(get_db)):
    _same(db, data)
    s = Supplier(**data.model_dump(), created_by_id=user.id)
    db.add(s)
    db.flush()
    audit(db, user, "supplier.create", s, name=s.name)
    db.commit()
    return {"id": s.id}


@router.put("/{sid}", status_code=204)
def update(sid: int, data: SupplierIn, user: User = Depends(writer), db: Session = Depends(get_db)):
    s = supplier_or_404(db, sid)
    _same(db, data, sid)
    for k, v in data.model_dump().items():
        setattr(s, k, v)
    audit(db, user, "supplier.update", s, name=s.name)
    db.commit()


@router.delete("/{sid}", status_code=204)
def archive(sid: int, user: User = Depends(writer), db: Session = Depends(get_db)):
    """Out of the list; the requests already made keep the name."""
    s = supplier_or_404(db, sid)
    s.archived = True
    audit(db, user, "supplier.delete", s, name=s.name)
    db.commit()


class StarIn(BaseModel):
    on: bool


@router.put("/{sid}/star", status_code=204)
def star(sid: int, data: StarIn, user: User = Depends(current_user), db: Session = Depends(get_db)):
    supplier_or_404(db, sid)
    had = db.get(SupplierStar, (sid, user.id))
    if data.on and not had:
        db.add(SupplierStar(supplier_id=sid, user_id=user.id))
    elif had and not data.on:
        db.delete(had)
    db.commit()
