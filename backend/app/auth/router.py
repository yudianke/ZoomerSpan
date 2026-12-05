import logging

from fastapi import APIRouter, Depends, Request, Response
from pydantic import BaseModel, ConfigDict

from ..services.errors import ServiceError
from .deps import Identity, auth_service, get_identity

log = logging.getLogger("app.auth")
router = APIRouter(prefix="/api/auth", tags=["auth"])


class Credentials(BaseModel):
    model_config = ConfigDict(extra="ignore")
    email: str
    password: str


def enabled_service(request: Request):
    auth = auth_service(request)
    if auth is None or not auth.settings.auth_enabled:
        raise ServiceError(404, "Accounts are disabled on this server.")
    return auth


def client_ip(request: Request) -> str:
    return request.client.host if request.client else "unknown"


def set_session_cookie(response: Response, auth, token: str):
    response.set_cookie(auth.settings.auth_cookie_name, token, max_age=auth.settings.auth_session_days * 86400,
                        httponly=True, samesite="lax", secure=auth.settings.auth_cookie_secure, path="/")


def session_body(user, merged: dict) -> dict:
    return {"user": user.public(), "merged": merged}


@router.post("/register", status_code=201)
def register(body: Credentials, request: Request, response: Response, identity: Identity = Depends(get_identity)):
    auth = enabled_service(request)
    user, token, merged = auth.register(body.email, body.password, client_ip(request), identity.anon_id)
    set_session_cookie(response, auth, token)
    return session_body(user, merged)


@router.post("/login")
def login(body: Credentials, request: Request, response: Response, identity: Identity = Depends(get_identity)):
    auth = enabled_service(request)
    user, token, merged = auth.login(body.email, body.password, client_ip(request), identity.anon_id)
    set_session_cookie(response, auth, token)
    return session_body(user, merged)


@router.post("/logout")
def logout(request: Request, response: Response):
    auth = enabled_service(request)
    auth.logout(request.cookies.get(auth.settings.auth_cookie_name))
    response.delete_cookie(auth.settings.auth_cookie_name, path="/", httponly=True, samesite="lax", secure=auth.settings.auth_cookie_secure)
    return {"ok": True}


@router.get("/me")
def me(request: Request, identity: Identity = Depends(get_identity)):
    """Always answers 200 so the UI can probe it: `auth_enabled` says whether to show account controls at all."""
    auth = auth_service(request)
    return {"auth_enabled": bool(auth and auth.settings.auth_enabled),
            "user": identity.user.public() if identity.user else None,
            "learner_id": identity.learner_id}
