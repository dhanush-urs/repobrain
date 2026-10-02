import sys
from pathlib import Path
import tempfile
import os

# Ensure apps/api is in the Python path
sys.path.insert(0, str(Path.cwd() / "apps" / "api"))

from app.parsers.java_parser import JavaParser

source = '''
public class UserService {
    public String getUser(String userId) {
        return userId;
    }
}

public class UserController {
    public String handleRequest(String userId) {
        UserService service = new UserService();
        return service.getUser(userId);
    }
}
'''

with tempfile.NamedTemporaryFile(mode='w', suffix='.java', delete=False) as f:
    f.write(source)
    f.flush()
    temp_path = f.name

try:
    parser = JavaParser()
    result = parser.parse(Path(temp_path))
    dependencies = result.get("dependencies", [])
    print("DEPENDENCIES:")
    for d in dependencies:
        print(f"{d['source_symbol']} -> {d['target_symbol']} ({d['edge_type']}) [basis={d.get('basis')}]")
finally:
    os.unlink(temp_path)
