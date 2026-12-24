from sqlalchemy.orm import Session

from ..models import Cat


def _legacy_alias(index: int) -> str | None:
    if 0 <= index < 26:
        return f"cat_{chr(ord('a') + index)}"
    return None


def cat_match_values(cat: Cat, index: int) -> set[str]:
    values = {str(cat.id), cat.name}
    legacy = _legacy_alias(index)
    if legacy:
        values.add(legacy)
    return values


def _get_cats(db: Session | None, owner_id: int | None) -> list[Cat]:
    if db is None:
        return []
    query = db.query(Cat)
    if owner_id is not None:
        query = query.filter(Cat.owner_id == owner_id)
    return query.order_by(Cat.id).all()


def resolve_cat(
    db: Session | None,
    cat_id: str | None,
    cats: list[Cat] | None = None,
    owner_id: int | None = None,
) -> Cat | None:
    if not cat_id or str(cat_id).strip() in {"", "unknown"}:
        return None
    key = str(cat_id).strip()
    if cats is None:
        cats = _get_cats(db, owner_id)
    for index, cat in enumerate(cats):
        if key in cat_match_values(cat, index):
            return cat
    return None


def resolve_cat_name(
    db: Session | None,
    cat_id: str | None,
    cats: list[Cat] | None = None,
    owner_id: int | None = None,
) -> str | None:
    cat = resolve_cat(db, cat_id, cats=cats, owner_id=owner_id)
    return cat.name if cat is not None else None


def cat_id_aliases(db: Session, cat_id: str | None, owner_id: int | None = None) -> set[str]:
    if not cat_id:
        return set()
    key = str(cat_id).strip()
    if not key:
        return set()
    aliases = {key}
    for index, cat in enumerate(_get_cats(db, owner_id)):
        values = cat_match_values(cat, index)
        if key in values:
            aliases.update(values)
            break
    return aliases
