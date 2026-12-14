"""Who can open each page.

Pages are born private. Access comes from the nearest page, going up, that doesn't just inherit: that one says who the
invited people are (one by one, a whole laboratory or the team of a project) and whether everyone on the server gets in. Whoever wrote a page, or the page that rules its access,
has full control. Server admins get no special pass here: being an admin does not open other people's pages.

The team of a project (ProjectMember) also opens the project's page and what is inside it, down to the first page that
has its own access: a page made private inside a project is private. A page that its author sent to someone to review, or to
sign as a witness, can be read by that person (only that page)."""

from fastapi import HTTPException
from sqlalchemy import or_, select
from sqlalchemy.orm import Session

from ..core.models import User
from ..labs.models import LabMembership
from .models import Entry, EntryGroupShare, EntryShare, Project, ProjectMember, ReviewRequest, Signature

NONE, VIEW, EDIT, FULL = range(4)
NAMES = {NONE: "none", VIEW: "view", EDIT: "edit", FULL: "full"}
ROLE = {"view": VIEW, "edit": EDIT}
TEAM = {"lead": EDIT, "member": EDIT, "viewer": VIEW}


def _rule(user: User, author: int, root_author: int, scope: str, server_role: str, share: str | None, team: int, asked: bool) -> int:
    if user.id in (author, root_author):
        level = FULL
    else:
        level = max(ROLE.get(share or "", NONE), ROLE[server_role] if scope == "server" else NONE, team, VIEW if asked else NONE)
    return level if user.can("member") else min(level, VIEW)


def my_groups(db: Session, user: User):
    """Condition: the groups this person is in now."""
    return or_(EntryGroupShare.lab_id.in_(select(LabMembership.lab_id).where(LabMembership.user_id == user.id)),
               EntryGroupShare.project_id.in_(select(ProjectMember.project_id).where(ProjectMember.user_id == user.id)))


def access_root(db: Session, e: Entry) -> Entry:
    """The page whose sharing settings apply to `e` (often `e` itself)."""
    while e.scope == "inherit" and e.parent_id is not None:
        e = db.get(Entry, e.parent_id)
    return e


def _path(db: Session, e: Entry) -> list[int]:
    """The page and the ones above it, up to the one whose sharing settings apply."""
    out = [e.id]
    while e.scope == "inherit" and e.parent_id is not None:
        e = db.get(Entry, e.parent_id)
        out.append(e.id)
    return out


def projects_over(db: Session, e: Entry) -> list[Project]:
    """Projects whose team can open this page."""
    return list(db.scalars(select(Project).where(Project.page_id.in_(_path(db, e)))))


def level(db: Session, user: User, e: Entry) -> int:
    root = access_root(db, e)
    share = db.get(EntryShare, (root.id, user.id))
    team = max((TEAM[r] for r in db.scalars(select(ProjectMember.role).join(Project, Project.id == ProjectMember.project_id).where(
        Project.page_id.in_(_path(db, e)), ProjectMember.user_id == user.id))), default=NONE)
    team = max([team, *(ROLE[r] for r in db.scalars(select(EntryGroupShare.role).where(EntryGroupShare.entry_id == root.id, my_groups(db, user))))])
    # whoever was asked to witness or review a page must be able to read it (only that page)
    asked = db.scalar(select(Signature.id).where(Signature.entry_id == e.id, Signature.user_id == user.id,
                                                   Signature.status != "declined").limit(1)) is not None or \
        db.scalar(select(ReviewRequest.id).where(ReviewRequest.entry_id == e.id, ReviewRequest.reviewer_id == user.id,
                                                 ReviewRequest.author_id == e.created_by_id,
                                                 ReviewRequest.status != "cancelled").limit(1)) is not None
    return _rule(user, e.created_by_id, root.created_by_id, root.scope, root.server_role, share.role if share else None, team, asked)


def get_entry(db: Session, user: User, entry_id: int, need: int = VIEW) -> Entry:
    """The page, or 404 when the person can't see it (so that nobody learns it exists) / 403 when they can't do that."""
    e = db.get(Entry, entry_id)
    have = level(db, user, e) if e is not None else NONE
    if have == NONE:
        raise HTTPException(404, "página não encontrada")
    if have < need:
        raise HTTPException(403, "você pode ler esta página, mas não mudá-la" if need == EDIT
                            else "só quem criou a página pode fazer isso")
    if need >= EDIT and e.trashed_at is not None:
        raise HTTPException(409, "esta página está na lixeira: restaure antes de mudar")
    return e


class Pages:
    """Every page the person can see, with one set of queries (for lists, search and the side tree)."""

    def __init__(self, db: Session, user: User, trashed: bool = False):
        rows = db.execute(select(Entry.id, Entry.parent_id, Entry.scope, Entry.server_role, Entry.created_by_id,
                                 Entry.trashed_at, Entry.position, Entry.icon)).all()
        self.rows = {r.id: r for r in rows}
        shares = dict(db.execute(select(EntryShare.entry_id, EntryShare.role).where(EntryShare.user_id == user.id)).all())
        shared = set(db.scalars(select(EntryShare.entry_id))) | set(db.scalars(select(EntryGroupShare.entry_id)))
        groups: dict[int, int] = {}
        for page, role in db.execute(select(EntryGroupShare.entry_id, EntryGroupShare.role).where(my_groups(db, user))):
            groups[page] = max(groups.get(page, NONE), ROLE[role])
        asked = set(db.scalars(select(Signature.entry_id).where(Signature.user_id == user.id, Signature.status != "declined")))
        asked |= set(db.scalars(select(ReviewRequest.entry_id).join(Entry, Entry.id == ReviewRequest.entry_id).where(
            ReviewRequest.reviewer_id == user.id, ReviewRequest.author_id == Entry.created_by_id, ReviewRequest.status != "cancelled")))
        self.mine: dict[int, str] = {}  # project page -> my role in its team
        teams: set[int] = set()  # project pages with somebody else in the team
        for page, uid, role in db.execute(select(Project.page_id, ProjectMember.user_id, ProjectMember.role).join(
                ProjectMember, ProjectMember.project_id == Project.id)):
            if uid == user.id:
                self.mine[page] = role
            if page in self.rows and uid != self.rows[page].created_by_id:
                teams.add(page)
        self.level: dict[int, int] = {}
        self.section: dict[int, str] = {}
        for r in rows:
            if (r.trashed_at is not None) != trashed:
                continue
            path = self.path(r.id)
            root = self.rows[path[-1]]
            team = max((TEAM[self.mine[i]] for i in path if i in self.mine), default=NONE)
            team = max(team, groups.get(root.id, NONE))
            lv = _rule(user, r.created_by_id, root.created_by_id, root.scope, root.server_role, shares.get(root.id), team, r.id in asked)
            if lv:
                self.level[r.id] = lv
                self.section[r.id] = ("server" if root.scope == "server" else
                                      "private" if root.created_by_id == user.id and root.id not in shared
                                      and not teams.intersection(path) else "shared")

    def path(self, eid: int) -> list[int]:
        r = self.rows[eid]
        out = [eid]
        while r.scope == "inherit" and r.parent_id is not None:
            r = self.rows[r.parent_id]
            out.append(r.id)
        return out

    def __contains__(self, eid: int) -> bool:
        return eid in self.level

    def parent(self, eid: int) -> int | None:
        """The page above, if the person can see it."""
        p = self.rows[eid].parent_id
        return p if p in self.level else None

    def below(self, eid: int) -> list[int]:
        """The page and the ones inside it, in the order of the side tree."""
        kids: dict[int | None, list[int]] = {}
        for i in self.level:
            kids.setdefault(self.rows[i].parent_id, []).append(i)
        out, stack = [], [eid]
        while stack:
            i = stack.pop()
            if i in self.level:
                out.append(i)
            stack += sorted(kids.get(i, []), key=lambda k: (self.rows[k].position, k), reverse=True)
        return out
