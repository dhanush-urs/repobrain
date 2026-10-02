"""
Database client - external boundary.
"""
class Database:
    def __init__(self):
        pass

    def query(self, sql: str, params: tuple):
        """Execute query - EXTERNAL_BOUNDARY"""
        # This is an external library call
        pass

    def execute(self, sql: str, params: tuple):
        """Execute statement - EXTERNAL_BOUNDARY"""
        # This is an external library call
        pass