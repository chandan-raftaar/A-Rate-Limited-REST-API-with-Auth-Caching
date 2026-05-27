from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.orm import Session
from sqlalchemy import func
from typing import Optional
from app.database import get_db, Item, User
from app.auth import get_current_user
from app.schemas import ItemCreate, ItemUpdate, ItemResponse, PaginatedItems, MessageResponse
from app.cache import cache_get, cache_set, cache_delete, cache_delete_pattern, make_cache_key
import math

router = APIRouter()


@router.post("/", response_model=ItemResponse, status_code=201)
async def create_item(
    payload: ItemCreate,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """Create a new item."""
    item = Item(**payload.model_dump(), owner_id=current_user.id)
    db.add(item)
    db.commit()
    db.refresh(item)

    # Bust list cache for this user
    await cache_delete_pattern(f"api:items:list:{current_user.id}:*")
    return item


@router.get("/", response_model=PaginatedItems)
async def list_items(
    page: int = Query(1, ge=1),
    per_page: int = Query(10, ge=1, le=100),
    search: Optional[str] = None,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """List items with pagination and optional search. Returns only the current user's items."""
    cache_key = make_cache_key("items", "list", str(current_user.id), str(page), str(per_page), search or "")
    cached = await cache_get(cache_key)
    if cached:
        return cached

    query = db.query(Item).filter(Item.owner_id == current_user.id, Item.is_active == True)
    if search:
        query = query.filter(Item.title.ilike(f"%{search}%"))

    total = query.count()
    items = query.offset((page - 1) * per_page).limit(per_page).all()

    result = PaginatedItems(
        items=[ItemResponse.model_validate(i) for i in items],
        total=total,
        page=page,
        per_page=per_page,
        pages=math.ceil(total / per_page) if total else 1,
    ).model_dump()

    await cache_set(cache_key, result, ttl=60)
    return result


@router.get("/{item_id}", response_model=ItemResponse)
async def get_item(
    item_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """Get a single item by ID."""
    cache_key = make_cache_key("items", str(item_id))
    cached = await cache_get(cache_key)
    if cached:
        # Ownership check even on cached data
        if not current_user.is_admin and cached["owner_id"] != current_user.id:
            raise HTTPException(status_code=403, detail="Not authorized")
        return cached

    item = db.query(Item).filter(Item.id == item_id).first()
    if not item:
        raise HTTPException(status_code=404, detail="Item not found")
    if not current_user.is_admin and item.owner_id != current_user.id:
        raise HTTPException(status_code=403, detail="Not authorized")

    result = ItemResponse.model_validate(item).model_dump()
    await cache_set(cache_key, result, ttl=120)
    return result


@router.patch("/{item_id}", response_model=ItemResponse)
async def update_item(
    item_id: int,
    payload: ItemUpdate,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """Update an item. Only the owner can update."""
    item = db.query(Item).filter(Item.id == item_id).first()
    if not item:
        raise HTTPException(status_code=404, detail="Item not found")
    if item.owner_id != current_user.id and not current_user.is_admin:
        raise HTTPException(status_code=403, detail="Not authorized")

    for field, value in payload.model_dump(exclude_unset=True).items():
        setattr(item, field, value)

    db.commit()
    db.refresh(item)

    await cache_delete(make_cache_key("items", str(item_id)))
    await cache_delete_pattern(f"api:items:list:{current_user.id}:*")
    return item


@router.delete("/{item_id}", response_model=MessageResponse)
async def delete_item(
    item_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """Delete an item. Only the owner can delete."""
    item = db.query(Item).filter(Item.id == item_id).first()
    if not item:
        raise HTTPException(status_code=404, detail="Item not found")
    if item.owner_id != current_user.id and not current_user.is_admin:
        raise HTTPException(status_code=403, detail="Not authorized")

    db.delete(item)
    db.commit()

    await cache_delete(make_cache_key("items", str(item_id)))
    await cache_delete_pattern(f"api:items:list:{current_user.id}:*")
    return {"message": "Item deleted successfully"}
