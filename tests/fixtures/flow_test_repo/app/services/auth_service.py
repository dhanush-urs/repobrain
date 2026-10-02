"""
Auth service with business logic.
"""
from app.repositories.user_repository import UserRepository
from app.services.audit_service import AuditService

class AuthService:
    def __init__(self):
        self.user_repo = UserRepository()
        self.audit_service = AuditService()

    def login(self, username: str, password: str) -> dict:
        """Login user - CALLS UserRepository.find_by_email"""
        user = self.user_repo.find_by_email(username)
        if user and user.check_password(password):
            self.audit_service.record_login(user.id)
            return {"success": True, "user_id": user.id}
        return {"success": False, "error": "Invalid credentials"}

    def register(self, username: str, email: str, password: str) -> dict:
        """Register user - CALLS UserRepository.create"""
        if self.user_repo.find_by_email(email):
            return {"success": False, "error": "Email already exists"}
        user = self.user_repo.create(username, email, password)
        self.audit_service.record_login(user.id)
        return {"success": True, "user_id": user.id}