"""
Test for auth service - CALLS AuthService.login
"""
import pytest
from app.services.auth_service import AuthService


def test_login():
    auth_service = AuthService()
    result = auth_service.login("test@example.com", "password123")
    assert "success" in result


def test_register():
    auth_service = AuthService()
    result = auth_service.register("newuser", "new@example.com", "password123")
    assert "success" in result