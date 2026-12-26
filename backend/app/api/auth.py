"""Authentication HTTP routes supporting HttpOnly session cookies and Bearer tokens."""

from fastapi import APIRouter, Depends, Request, Response, status
from pydantic import BaseModel, Field

from app.api.deps import AppContainer, extract_request_token, get_container, get_current_user
from app.domain.dataset import UserAccount

router = APIRouter(prefix="/api/v1/auth", tags=["auth"])


class CredentialsRequest(BaseModel):
    username: str = Field(min_length=3, max_length=32)
    password: str = Field(min_length=8, max_length=128)


class AuthSessionResponse(BaseModel):
    user: UserAccount
    access_token: str


def _attach_cookie(response: Response, container: AppContainer, token: str) -> None:
    cfg = container.settings
    response.set_cookie(
        key=cfg.session_cookie_name,
        value=token,
        max_age=cfg.session_ttl_seconds,
        httponly=True,
        samesite="lax",
        secure=cfg.session_cookie_secure,
        path="/",
    )


@router.post("/register", response_model=AuthSessionResponse, status_code=status.HTTP_201_CREATED)
async def register(
    body: CredentialsRequest,
    response: Response,
    container: AppContainer = Depends(get_container),
) -> AuthSessionResponse:
    user, token = await container.auth_service.register(
        username=body.username, password=body.password
    )
    _attach_cookie(response, container, token)
    return AuthSessionResponse(user=user, access_token=token)


@router.post("/login", response_model=AuthSessionResponse)
async def login(
    body: CredentialsRequest,
    response: Response,
    container: AppContainer = Depends(get_container),
) -> AuthSessionResponse:
    user, token = await container.auth_service.login(username=body.username, password=body.password)
    _attach_cookie(response, container, token)
    return AuthSessionResponse(user=user, access_token=token)


@router.post("/logout", status_code=status.HTTP_204_NO_CONTENT)
async def logout(
    request: Request,
    response: Response,
    container: AppContainer = Depends(get_container),
) -> None:
    token = extract_request_token(request, container.settings.session_cookie_name)
    await container.auth_service.logout(token)
    response.delete_cookie(key=container.settings.session_cookie_name, path="/")


@router.get("/me", response_model=UserAccount)
async def current_profile(user: UserAccount = Depends(get_current_user)) -> UserAccount:
    return user
