import re

with open("apps/api/app/services/overview_insights_service.py", "r") as f:
    content = f.read()

# Replace the excluded_rows logic
old_logic = """        excluded_rows = self.db.execute(
            select(File.path).where(
                File.repository_id == repository_id,
                File.parse_status == "excluded"
            ).limit(100) # limit for UI sanity
        ).all()
        
        excluded_files_list = [{"path": row[0], "reason": "ignored"} for row in excluded_rows]"""

new_logic = """        excluded_rows = self.db.execute(
            select(File.path, File.is_generated, File.is_vendor).where(
                File.repository_id == repository_id,
                (File.is_generated == True) | (File.is_vendor == True)
            ).limit(100)
        ).all()
        
        excluded_files_list = []
        for path, is_gen, is_vendor in excluded_rows:
            reason = "vendor dependency" if is_vendor else ("generated code" if is_gen else "ignored")
            excluded_files_list.append({"path": path, "reason": reason})
"""

content = content.replace(old_logic, new_logic)

with open("apps/api/app/services/overview_insights_service.py", "w") as f:
    f.write(content)
