"""Computing time: group servers, clusters and external HPC allocations; CPU/GPU hours per person and project."""

from datetime import datetime

from sqlalchemy import Float, ForeignKey, Integer, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column, relationship

from ..core.models import User
from ..db import Base, utcnow
from ..labs.models import Lab

RESOURCE_KINDS = ("cluster", "server", "workstation", "gpu", "cloud", "external")
SCHEDULERS = ("slurm", "pbs", "sge", "lsf", "none")


class ComputeResource(Base):
    __tablename__ = "compute_resources"

    id: Mapped[int] = mapped_column(primary_key=True)
    lab_id: Mapped[int] = mapped_column(ForeignKey("labs.id"), index=True)
    name: Mapped[str] = mapped_column(String(120))
    kind: Mapped[str] = mapped_column(String(12), default="cluster")
    hostname: Mapped[str] = mapped_column(String(200), default="")
    scheduler: Mapped[str] = mapped_column(String(8), default="slurm")
    cores: Mapped[int | None] = mapped_column(Integer)
    gpus: Mapped[int | None] = mapped_column(Integer)
    gpu_model: Mapped[str] = mapped_column(String(80), default="")
    memory_gb: Mapped[float | None] = mapped_column(Float)
    monthly_core_hours: Mapped[float | None] = mapped_column(Float)  # allocation of the whole group
    allocation_ends: Mapped[datetime | None]  # external HPC project end
    equipment_id: Mapped[int | None] = mapped_column(ForeignKey("equipment.id", ondelete="SET NULL"))  # to book it
    description: Mapped[str] = mapped_column(Text, default="")
    token_hash: Mapped[str] = mapped_column(String(64), default="")
    last_ingest_at: Mapped[datetime | None]
    active: Mapped[bool] = mapped_column(default=True)
    created_at: Mapped[datetime] = mapped_column(default=utcnow)

    lab: Mapped[Lab] = relationship()


class ComputeAccount(Base):
    """Cluster login → Quanta user (so imported jobs land on the right person)."""

    __tablename__ = "compute_accounts"
    __table_args__ = (UniqueConstraint("resource_id", "remote_username"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    resource_id: Mapped[int] = mapped_column(ForeignKey("compute_resources.id", ondelete="CASCADE"), index=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"))
    remote_username: Mapped[str] = mapped_column(String(80))

    user: Mapped[User] = relationship()


class ComputeQuota(Base):
    """Monthly core-hours (and GPU-hours) for one person on one resource."""

    __tablename__ = "compute_quotas"
    __table_args__ = (UniqueConstraint("resource_id", "user_id"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    resource_id: Mapped[int] = mapped_column(ForeignKey("compute_resources.id", ondelete="CASCADE"), index=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"))
    core_hours: Mapped[float | None] = mapped_column(Float)
    gpu_hours: Mapped[float | None] = mapped_column(Float)
    alerted: Mapped[str] = mapped_column(String(20), default="")  # "2026-12:80" — already warned this month

    user: Mapped[User] = relationship()


class ComputeJob(Base):
    __tablename__ = "compute_jobs"
    __table_args__ = (UniqueConstraint("resource_id", "job_id"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    resource_id: Mapped[int] = mapped_column(ForeignKey("compute_resources.id", ondelete="CASCADE"), index=True)
    user_id: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"), index=True)
    remote_user: Mapped[str] = mapped_column(String(80), default="")
    job_id: Mapped[str | None] = mapped_column(String(80))  # scheduler id; None for hand-typed usage
    name: Mapped[str] = mapped_column(String(200), default="")
    account: Mapped[str] = mapped_column(String(80), default="")  # scheduler account / project code
    project_id: Mapped[int | None] = mapped_column(ForeignKey("projects.id", ondelete="SET NULL"))
    start: Mapped[datetime] = mapped_column(index=True)
    end: Mapped[datetime]
    cores: Mapped[int] = mapped_column(Integer, default=1)
    gpus: Mapped[int] = mapped_column(Integer, default=0)
    core_hours: Mapped[float] = mapped_column(Float)
    gpu_hours: Mapped[float] = mapped_column(Float, default=0)
    state: Mapped[str] = mapped_column(String(20), default="COMPLETED")
    source: Mapped[str] = mapped_column(String(8), default="manual")  # manual | auto
    note: Mapped[str] = mapped_column(String(500), default="")
    created_at: Mapped[datetime] = mapped_column(default=utcnow)

    user: Mapped[User | None] = relationship()
