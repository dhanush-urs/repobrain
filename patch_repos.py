import re

with open("apps/api/app/api/v1/repos.py", "r") as f:
    content = f.read()

# We need to import OperationalError and ProgrammingError
import_marker = "from sqlalchemy import select"
import_replacement = "from sqlalchemy import select\nfrom sqlalchemy.exc import OperationalError, ProgrammingError"
content = content.replace(import_marker, import_replacement)

# Update create_repo error handling
search_marker = """    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))
    except Exception as e:
        logger.exception("Failed to persist repository")
        raise HTTPException(status_code=500, detail={"message": "Failed to create repository", "error": str(e)})"""

replacement = """    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))
    except (OperationalError, ProgrammingError) as e:
        logger.exception("Database schema mismatch during repository creation")
        raise HTTPException(
            status_code=500,
            detail={
                "error_type": "schema_mismatch",
                "message": "Database schema is outdated. Migration required.",
                "details": str(e)
            }
        )
    except Exception as e:
        logger.exception("Failed to persist repository")
        raise HTTPException(status_code=500, detail={"error_type": "database_error", "message": "Failed to create repository", "error": str(e)})"""

content = content.replace(search_marker, replacement)

with open("apps/api/app/api/v1/repos.py", "w") as f:
    f.write(content)

print("repos.py patched")
