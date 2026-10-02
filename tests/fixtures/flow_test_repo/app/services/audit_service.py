"""
Audit service for recording events.
"""
class AuditService:
    def __init__(self):
        pass

    def record_login(self, user_id: int):
        """Record login event - CALLS Database.execute (external)"""
        # This would call an external database
        pass