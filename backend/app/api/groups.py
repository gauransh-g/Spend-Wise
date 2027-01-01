import secrets

from fastapi import APIRouter, Depends, HTTPException, Response
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.api.auth import get_current_user
from app.core.database import get_db
from app.core.rate_limit import check_rate
from app.models.models import Group, GroupExpense, GroupMember, Settlement, Split, User
from app.schemas.schemas import GroupCreate, GroupDetail, GroupExpenseCreate, GroupSummary, InvitePreview, JoinGroup, MemberAdd, SettlementCreate
from app.services import finance
from app.services.split_service import equal_split, simplify_debts, to_minor

router = APIRouter(prefix="/groups", tags=["Groups & Splits"])
MAX_MEMBERS = 50


def membership(db: Session, user: User, group_id: str) -> tuple[Group, GroupMember]:
    """Every group route goes through here. Outsiders get 404, so they can't tell which groups exist."""
    group = db.get(Group, group_id)
    me = next((m for m in group.members if m.user_id == user.id), None) if group else None
    if not me:
        raise HTTPException(404, "Group not found")
    return group, me


def detail(group: Group, me: GroupMember) -> dict:
    net, names = finance.group_net(group), {m.id: m.name for m in group.members}
    return {
        "id": group.id, "name": group.name, "description": group.description, "invite_code": group.invite_code,
        "my_member_id": me.id, "is_owner": group.created_by == me.user_id, "members": group.members,
        "balances": {m: v / 100 for m, v in net.items()},
        "suggested": [{"payer_id": p, "payer_name": names[p], "payee_id": c, "payee_name": names[c], "amount": a} for p, c, a in simplify_debts(net)],
        "expenses": group.expenses, "settlements": group.settlements,
    }


def refreshed(db: Session, user: User, group_id: str) -> dict:
    db.commit()
    db.expire_all()
    return detail(*membership(db, user, group_id))


@router.get("/", response_model=list[GroupSummary])
def list_groups(user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    return [{"id": g.id, "name": g.name, "description": g.description, "member_count": len(g.members),
             "total_spent": round(sum(e.amount for e in g.expenses), 2), "my_balance": finance.group_net(g)[me.id] / 100}
            for g, me in finance.user_groups(db, user)]


@router.post("/", response_model=GroupDetail, status_code=201)
def create_group(data: GroupCreate, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    names = [user.full_name, *data.member_names]
    if len({n.lower() for n in names}) != len(names):
        raise HTTPException(422, "Each member needs a different name")
    group = Group(name=data.name, description=data.description, created_by=user.id, invite_code=secrets.token_urlsafe(12))
    group.members = [GroupMember(name=n, user_id=user.id if i == 0 else None) for i, n in enumerate(names)]
    db.add(group)
    db.flush()
    return refreshed(db, user, group.id)


def by_code(db: Session, user: User, code: str) -> Group:
    check_rate(f"invite:{user.id}", 20, 300)
    group = db.scalar(select(Group).where(Group.invite_code == code.strip()))
    if not group:
        raise HTTPException(404, "That invite code isn't valid")
    return group


@router.get("/invite/{code}", response_model=InvitePreview)
def preview_invite(code: str, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    group = by_code(db, user, code)
    return {"group_name": group.name, "already_member": any(m.user_id == user.id for m in group.members),
            "open_seats": [m for m in group.members if not m.user_id]}


@router.post("/join", response_model=GroupDetail)
def join_group(data: JoinGroup, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    group = by_code(db, user, data.invite_code)
    if any(m.user_id == user.id for m in group.members):
        raise HTTPException(409, "You're already in this group")
    if data.member_id:
        seat = db.scalar(select(GroupMember).where(GroupMember.id == data.member_id, GroupMember.group_id == group.id,
                                                   GroupMember.user_id.is_(None)).with_for_update())
        if not seat:
            raise HTTPException(409, "Someone has already taken that place")
        seat.user_id = user.id
    else:
        _add_member(group, user.full_name, user.id)
    try:
        db.flush()
    except IntegrityError:
        raise HTTPException(409, "You're already in this group") from None
    return refreshed(db, user, group.id)


def _add_member(group: Group, name: str, user_id: str | None = None) -> None:
    if len(group.members) >= MAX_MEMBERS:
        raise HTTPException(422, f"Groups can have up to {MAX_MEMBERS} members")
    if any(m.name.lower() == name.lower() for m in group.members):
        if not user_id:
            raise HTTPException(409, "Someone in this group already has that name")
        name = f"{name[:80]} ({secrets.token_hex(2)})"
    group.members.append(GroupMember(name=name, user_id=user_id))


@router.get("/{group_id}", response_model=GroupDetail)
def get_group(group_id: str, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    return detail(*membership(db, user, group_id))


@router.delete("/{group_id}", status_code=204)
def delete_group(group_id: str, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    group, _ = membership(db, user, group_id)
    if group.created_by != user.id:
        raise HTTPException(403, "Only the person who created this group can delete it")
    db.delete(group)
    db.commit()
    return Response(status_code=204)


@router.post("/{group_id}/members", response_model=GroupDetail, status_code=201)
def add_member(group_id: str, data: MemberAdd, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    group, _ = membership(db, user, group_id)
    _add_member(group, data.name)
    return refreshed(db, user, group_id)


@router.post("/{group_id}/expenses", response_model=GroupDetail, status_code=201)
def add_expense(group_id: str, data: GroupExpenseCreate, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    group, _ = membership(db, user, group_id)
    members = [m.id for m in group.members]
    amount = round(data.amount, 2)
    if data.splits:
        owed = {s.member_id: round(s.amount_owed, 2) for s in data.splits if s.amount_owed > 0}
        if len({s.member_id for s in data.splits}) != len(data.splits):
            raise HTTPException(422, "A member appears twice in the split")
        if sum(map(to_minor, owed.values())) != to_minor(amount):
            raise HTTPException(422, "The shares must add up to the total")
    else:
        owed = equal_split(amount, members)
    if data.paid_by not in members or not set(owed) <= set(members):
        raise HTTPException(422, "Everyone in the split must be a member of this group")
    db.add(GroupExpense(group_id=group.id, paid_by=data.paid_by, amount=amount, description=data.description,
                        splits=[Split(member_id=m, amount_owed=a) for m, a in owed.items()]))
    return refreshed(db, user, group_id)


@router.delete("/{group_id}/expenses/{expense_id}", response_model=GroupDetail)
def delete_expense(group_id: str, expense_id: str, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    group, _ = membership(db, user, group_id)
    expense = next((e for e in group.expenses if e.id == expense_id), None)
    if not expense:
        raise HTTPException(404, "Expense not found")
    db.delete(expense)
    return refreshed(db, user, group_id)


@router.post("/{group_id}/settlements", response_model=GroupDetail, status_code=201)
def settle(group_id: str, data: SettlementCreate, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    """Record a payment made outside the app."""
    group, _ = membership(db, user, group_id)
    db.execute(select(Group.id).where(Group.id == group_id).with_for_update())  # so a double click can't record it twice
    db.expire_all()
    net = finance.group_net(group)
    if data.payer_id not in net or data.payee_id not in net or data.payer_id == data.payee_id:
        raise HTTPException(422, "Choose two different members of this group")
    if to_minor(data.amount) > min(-net[data.payer_id], net[data.payee_id]):
        raise HTTPException(409, "That's more than is owed. The balances may have changed, so please refresh.")
    db.add(Settlement(group_id=group.id, **data.model_dump()))
    return refreshed(db, user, group_id)
