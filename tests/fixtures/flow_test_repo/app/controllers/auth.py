"""
Auth controller with route handlers.
"""
from fastapi import APIRouter
from app.services.auth_service import AuthService

router = APIRouter(prefix="/auth", tags=["auth"])
auth_service = AuthService()


@router.post("/login")
async def login(username: str, password: str):
    """Login endpoint - HANDLES POST /auth/login"""
    return auth_service.login(username, password)


@router.post("/register")
async def register(username: str, email: str, password: str):
    """Register endpoint - HANDLES POST /auth/register"""
    return auth_service.register(username, email, password)