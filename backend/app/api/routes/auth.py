from __future__ import annotations

import hashlib
import secrets
from datetime import UTC, datetime, timedelta

from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerificationError
from fastapi import APIRouter, Depends, HTTPException, Request, Response
from sqlalchemy import delete, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.database import get_db
from app.models import AuthSession, User
from app.schemas.api import AuthCredentials, UserRead

router = APIRouter(prefix="/api/v1/auth", tags=["Авторизация"])
password_hasher = PasswordHasher()


def utcnow() -> datetime:
    return datetime.now(UTC).replace(tzinfo=None)


def token_digest(token: str) -> str:
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


def invalid_credentials() -> HTTPException:
    return HTTPException(
        401,
        detail={
            "code": "invalid_credentials",
            "message": "Неверный логин или пароль.",
        },
        headers={"WWW-Authenticate": "Cookie"},
    )


def set_session_cookie(response: Response, token: str) -> None:
    settings = get_settings()
    lifetime = timedelta(days=settings.session_lifetime_days)
    response.set_cookie(
        key=settings.session_cookie_name,
        value=token,
        max_age=int(lifetime.total_seconds()),
        expires=datetime.now(UTC) + lifetime,
        path="/",
        secure=settings.session_cookie_secure,
        httponly=True,
        samesite="lax",
    )


def clear_session_cookie(response: Response) -> None:
    settings = get_settings()
    response.delete_cookie(
        key=settings.session_cookie_name,
        path="/",
        secure=settings.session_cookie_secure,
        httponly=True,
        samesite="lax",
    )


def create_session(db: Session, user: User) -> str:
    raw_token = secrets.token_urlsafe(32)
    now = utcnow()
    db.execute(delete(AuthSession).where(AuthSession.expires_at <= now))
    db.add(
        AuthSession(
            token_hash=token_digest(raw_token),
            user_id=user.id,
            created_at=now,
            expires_at=now + timedelta(days=get_settings().session_lifetime_days),
        )
    )
    return raw_token


def get_current_user(
    request: Request, db: Session = Depends(get_db)
) -> User:
    now = utcnow()
    db.execute(delete(AuthSession).where(AuthSession.expires_at <= now))
    db.commit()
    raw_token = request.cookies.get(get_settings().session_cookie_name)
    if not raw_token:
        raise HTTPException(
            401,
            detail={"code": "authentication_required", "message": "Требуется вход."},
            headers={"WWW-Authenticate": "Cookie"},
        )
    row = db.execute(
        select(AuthSession, User)
        .join(User, User.id == AuthSession.user_id)
        .where(
            AuthSession.token_hash == token_digest(raw_token),
            AuthSession.expires_at > now,
            User.is_active.is_(True),
        )
    ).one_or_none()
    if row is None:
        raise HTTPException(
            401,
            detail={"code": "authentication_required", "message": "Требуется вход."},
            headers={"WWW-Authenticate": "Cookie"},
        )
    session, user = row
    session.last_seen_at = now
    db.commit()
    db.info["current_user_id"] = user.id
    return user


@router.post("/register", response_model=UserRead, status_code=201)
def register(payload: AuthCredentials, response: Response, db: Session = Depends(get_db)):
    user = User(
        login=payload.login,
        password_hash=password_hasher.hash(payload.password),
        is_active=True,
    )
    try:
        db.add(user)
        db.flush()
        raw_token = create_session(db, user)
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        if db.scalar(select(User.id).where(User.login == payload.login)) is None:
            raise
        raise HTTPException(
            409,
            detail={
                "code": "login_already_exists",
                "message": "Пользователь с таким логином уже существует.",
            },
        ) from exc
    db.refresh(user)
    set_session_cookie(response, raw_token)
    return user


@router.post("/login", response_model=UserRead)
def login(
    payload: AuthCredentials,
    request: Request,
    response: Response,
    db: Session = Depends(get_db),
):
    user = db.scalar(
        select(User).where(
            User.login == payload.login,
            User.is_active.is_(True),
        )
    )
    if user is None:
        raise invalid_credentials()
    try:
        password_hasher.verify(user.password_hash, payload.password)
    except (VerificationError, InvalidHashError) as exc:
        raise invalid_credentials() from exc
    previous_token = request.cookies.get(get_settings().session_cookie_name)
    if previous_token:
        db.execute(
            delete(AuthSession).where(
                AuthSession.token_hash == token_digest(previous_token)
            )
        )
    if password_hasher.check_needs_rehash(user.password_hash):
        user.password_hash = password_hasher.hash(payload.password)
    raw_token = create_session(db, user)
    db.commit()
    set_session_cookie(response, raw_token)
    return user


@router.post("/logout", status_code=204)
def logout(
    request: Request, response: Response, db: Session = Depends(get_db)
) -> Response:
    raw_token = request.cookies.get(get_settings().session_cookie_name)
    if raw_token:
        db.execute(
            delete(AuthSession).where(AuthSession.token_hash == token_digest(raw_token))
        )
        db.commit()
    clear_session_cookie(response)
    response.status_code = 204
    return response


@router.get("/me", response_model=UserRead)
def me(user: User = Depends(get_current_user)):
    return user
