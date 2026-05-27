from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session
from typing import List
from app.database import get_db, User
from app.auth import get_current_user, get_current_admin, hash_password
from app.schemas import UserResponse, UserUpdate, MessageResponse
from app.cache import cache_get, cache_set, cache_delete, make_cache_key

router = APIRouter()


@router.get("/", response_model=List[UserResponse])
async def list_users(
    skip: int = 0,
    limit: int = 20,
    db: Session = Depends(get_db),
    _: User = Depends(get_current_admin),  # admin only
):
    """List all users (admin only)."""
    cache_key = make_cache_key("users", "list", str(skip), str(limit))
    cached = await cache_get(cache_key)
    if cached:
        return cached

    users = db.query(User).offset(skip).limit(limit).all()
    result = [UserResponse.model_validate(u).model_dump() for u in users]
    await cache_set(cache_key, result, ttl=60)
    return result


@router.get("/{user_id}", response_model=UserResponse)
async def get_user(
    user_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """Get a user by ID. Users can only view themselves; admins can view anyone."""
    if current_user.id != user_id and not current_user.is_admin:
        raise HTTPException(status_code=403, detail="Not authorized")

    cache_key = make_cache_key("users", str(user_id))
    cached = await cache_get(cache_key)
    if cached:
        return cached

    user = db.query(User).filter(User.id == user_id).first()
    if not user:
        raise HTTPException(status_code=404, detail="User not found")

    result = UserResponse.model_validate(user).model_dump()
    await cache_set(cache_key, result, ttl=120)
    return result


@router.patch("/{user_id}", response_model=UserResponse)
async def update_user(
    user_id: int,
    payload: UserUpdate,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """Update a user. Users can only update themselves."""
    if current_user.id != user_id and not current_user.is_admin:
        raise HTTPException(status_code=403, detail="Not authorized")

    user = db.query(User).filter(User.id == user_id).first()
    if not user:
        raise HTTPException(status_code=404, detail="User not found")

    update_data = payload.model_dump(exclude_unset=True)
    for field, value in update_data.items():
        setattr(user, field, value)

    db.commit()
    db.refresh(user)

    # Invalidate caches
    await cache_delete(make_cache_key("users", str(user_id)))
    await cache_delete(make_cache_key("users", "list", "0", "20"))

    return user


@router.delete("/{user_id}", response_model=MessageResponse)
async def delete_user(
    user_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """Soft-delete (deactivate) a user."""
    if current_user.id != user_id and not current_user.is_admin:
        raise HTTPException(status_code=403, detail="Not authorized")

    user = db.query(User).filter(User.id == user_id).first()
    if not user:
        raise HTTPException(status_code=404, detail="User not found")

    user.is_active = False
    db.commit()

    await cache_delete(make_cache_key("users", str(user_id)))
    return {"message": "User deactivated successfully"}
