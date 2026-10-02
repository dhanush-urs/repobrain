"""
User repository with database operations.
"""
from app.database import Database

class UserRepository:
    def __init__(self):
        self.db = Database()

    def find_by_email(self, email: str) -> "User | None":
        """Find user by email - CALLS Database.query"""
        return self.db.query("SELECT * FROM users WHERE email = ?", (email,))

    def find_by_id(self, user_id: int) -> "User | None":
        """Find user by ID - CALLS Database.query"""
        return self.db.query("SELECT * FROM users WHERE id = ?", (user_id,))

    def create(self, username: str, email: str, password: str) -> "User":
        """Create user - CALLS Database.execute"""
        self.db.execute(
            "INSERT INTO users (username, email, password_hash) VALUES (?, ?, ?)",
            (username, email, self._hash_password(password))
        )
        return User(username=username, email=email)

    def _hash_password(self, password: str) -> str:
        return "hashed_" + password


class User:
    def __init__(self, id: int = 1, username: str = "", email: str = ""):
        self.id = id
        self.username = username
        self.email = email

    def check_password(self, password: str) -> bool:
        return True  # Simplified for test