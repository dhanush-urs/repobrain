"""
Negative/Adversarial tests for ORM/Database detection.
These tests verify that false positives are NOT detected.
"""
import tempfile
import os
from pathlib import Path

import pytest

from app.parsers.java_treesitter_parser import JavaTreeSitterParser
from app.parsers.python_parser import PythonParser
from app.parsers.javascript_parser import JavaScriptTreeSitterParser


class TestORMNegativeCases:
    """Test cases that should NOT produce ORM evidence."""

    def test_java_class_no_orm_evidence(self):
        """Plain Java class with no JPA annotations."""
        java_code = '''
package com.example;

public class User {
    private Long id;
    private String email;
    private String name;
    
    public User() {}
    public Long getId() { return id; }
    public void setId(Long id) { this.id = id; }
    public String getEmail() { return email; }
    public void setEmail(String email) { this.email = email; }
    public String getName() { return name; }
    public void setName(String name) { this.name = name; }
}
'''
        with tempfile.NamedTemporaryFile(mode='w', suffix='.java', delete=False) as f:
            f.write(java_code)
            f.flush()
            try:
                parser = JavaTreeSitterParser()
                result = parser.parse(Path(f.name))
                
                assert result["error"] is None
                orm = result.get("orm_evidence")
                assert orm is not None
                assert len(orm["models"]) == 0
                assert len(orm["repositories"]) == 0
                assert len(orm["database_clients"]) == 0
            finally:
                os.unlink(f.name)

    def test_java_class_with_arbitrary_save(self):
        """Class with .save() method but no ORM framework."""
        java_code = '''
package com.example;

public class User {
    private Long id;
    private String email;
    
    public void save() {
        // Just a regular method, not ORM
        System.out.println("Saving user");
    }
    
    public User find() {
        return new User();
    }
}
'''
        with tempfile.NamedTemporaryFile(mode='w', suffix='.java', delete=False) as f:
            f.write(java_code)
            f.flush()
            try:
                parser = JavaTreeSitterParser()
                result = parser.parse(Path(f.name))
                
                assert result["error"] is None
                orm = result.get("orm_evidence")
                assert orm is not None
                assert len(orm["models"]) == 0
                assert len(orm["repositories"]) == 0
            finally:
                os.unlink(f.name)

    def test_java_sql_in_logger_string(self):
        """SQL inside logger strings should not be detected."""
        java_code = '''
package com.example;

import org.slf4j.Logger;
import org.slf4j.LoggerFactory;

public class UserService {
    private static final Logger log = LoggerFactory.getLogger(UserService.class);
    
    public void process() {
        log.info("Executing SQL: SELECT * FROM users WHERE id = 1");
        log.debug("INSERT INTO users (name) VALUES ('test')");
    }
}
'''
        with tempfile.NamedTemporaryFile(mode='w', suffix='.java', delete=False) as f:
            f.write(java_code)
            f.flush()
            try:
                parser = JavaTreeSitterParser()
                result = parser.parse(Path(f.name))
                
                assert result["error"] is None
                orm = result.get("orm_evidence")
                assert orm is not None
                assert len(orm["models"]) == 0
                assert len(orm["raw_sql"]) == 0
            finally:
                os.unlink(f.name)

    def test_java_sql_in_comments(self):
        """SQL inside comments should not be detected."""
        java_code = '''
package com.example;

public class UserService {
    /*
     * SQL: SELECT * FROM users WHERE active = 1
     * UPDATE users SET last_login = NOW() WHERE id = ?
     */
    public void process() {
        // INSERT INTO audit_log VALUES (1, 'login')
        System.out.println("Processing");
    }
}
'''
        with tempfile.NamedTemporaryFile(mode='w', suffix='.java', delete=False) as f:
            f.write(java_code)
            f.flush()
            try:
                parser = JavaTreeSitterParser()
                result = parser.parse(Path(f.name))
                
                assert result["error"] is None
                orm = result.get("orm_evidence")
                assert orm is not None
                assert len(orm["models"]) == 0
                assert len(orm["raw_sql"]) == 0
            finally:
                os.unlink(f.name)

    def test_java_unrelated_imports(self):
        """Unrelated imports should not trigger ORM detection."""
        java_code = '''
package com.example;

import javax.persistence.Entity;
import javax.persistence.Table;
import javax.persistence.Id;
import java.util.List;
import java.util.ArrayList;

public class User {
    private List<String> roles = new ArrayList<>();
    
    public void addRole(String role) {
        roles.add(role);
    }
}
'''
        with tempfile.NamedTemporaryFile(mode='w', suffix='.java', delete=False) as f:
            f.write(java_code)
            f.flush()
            try:
                parser = JavaTreeSitterParser()
                result = parser.parse(Path(f.name))
                
                assert result["error"] is None
                orm = result.get("orm_evidence")
                assert orm is not None
                assert len(orm["models"]) == 0
                assert len(orm["repositories"]) == 0
            finally:
                os.unlink(f.name)


class TestORMNegativePython:
    """Python negative test cases."""

    def test_python_class_no_orm_evidence(self):
        """Plain Python class with no ORM framework."""
        python_code = '''
class User:
    def __init__(self, id: int, email: str, name: str):
        self.id = id
        self.email = email
        self.name = name
    
    def save(self):
        print("Saving user")
    
    def find(self):
        return User(1, "test@test.com", "Test")
'''
        with tempfile.NamedTemporaryFile(mode='w', suffix='.py', delete=False) as f:
            f.write(python_code)
            f.flush()
            try:
                parser = PythonParser()
                result = parser.parse(Path(f.name))
                
                assert result["error"] is None
                orm = result.get("orm_evidence")
                assert orm is not None
                assert len(orm["models"]) == 0
                assert len(orm["repositories"]) == 0
                assert len(orm["database_clients"]) == 0
            finally:
                os.unlink(f.name)

    def test_python_sql_in_logger(self):
        """SQL in Python logger strings."""
        python_code = '''
import logging

logger = logging.getLogger(__name__)

def process_user():
    logger.info("Executing SQL: SELECT * FROM users WHERE id = 1")
    logger.debug("INSERT INTO users (name) VALUES ('test')")
'''
        with tempfile.NamedTemporaryFile(mode='w', suffix='.py', delete=False) as f:
            f.write(python_code)
            f.flush()
            try:
                parser = PythonParser()
                result = parser.parse(Path(f.name))
                
                assert result["error"] is None
                orm = result.get("orm_evidence")
                assert orm is not None
                assert len(orm["models"]) == 0
                assert len(orm["raw_sql"]) == 0
            finally:
                os.unlink(f.name)

    def test_python_sql_in_comments(self):
        """SQL in Python comments."""
        python_code = '''
# SQL: SELECT * FROM users WHERE active = 1
# UPDATE users SET last_login = NOW() WHERE id = ?
def process_user():
    pass
'''
        with tempfile.NamedTemporaryFile(mode='w', suffix='.py', delete=False) as f:
            f.write(python_code)
            f.flush()
            try:
                parser = PythonParser()
                result = parser.parse(Path(f.name))
                
                assert result["error"] is None
                orm = result.get("orm_evidence")
                assert orm is not None
                assert len(orm["models"]) == 0
                assert len(orm["raw_sql"]) == 0
            finally:
                os.unlink(f.name)

    def test_python_arbitrary_save_find(self):
        """Arbitrary .save() and .find() methods."""
        python_code = '''
class User:
    def save(self):
        """Just a regular method"""
        pass
    
    def find(self):
        return self
    
    def filter(self):
        return []
'''
        with tempfile.NamedTemporaryFile(mode='w', suffix='.py', delete=False) as f:
            f.write(python_code)
            f.flush()
            try:
                parser = PythonParser()
                result = parser.parse(Path(f.name))
                
                assert result["error"] is None
                orm = result.get("orm_evidence")
                assert orm is not None
                assert len(orm["models"]) == 0
                assert len(orm["repositories"]) == 0
            finally:
                os.unlink(f.name)


class TestORMNegativeJavaScript:
    """JavaScript/TypeScript negative test cases."""

    def test_js_class_no_orm_evidence(self):
        """Plain TypeScript class with no ORM."""
        ts_code = '''
class User {
    id: number;
    email: string;
    name: string;
    
    constructor(id: number, email: string, name: string) {
        this.id = id;
        this.email = email;
        this.name = name;
    }
    
    save() {
        console.log("Saving user");
    }
    
    find() {
        return new User(1, "test@test.com", "Test");
    }
}
'''
        with tempfile.NamedTemporaryFile(mode='w', suffix='.ts', delete=False) as f:
            f.write(ts_code)
            f.flush()
            try:
                parser = JavaScriptTreeSitterParser()
                result = parser.parse(Path(f.name))
                
                assert result["error"] is None
                orm = result.get("orm_evidence")
                assert orm is not None
                assert len(orm["models"]) == 0
                assert len(orm["repositories"]) == 0
                assert len(orm["database_clients"]) == 0
            finally:
                os.unlink(f.name)

    def test_js_sql_in_logger(self):
        """SQL in JavaScript logger strings."""
        ts_code = '''
import { Logger } from 'logger';

const logger = new Logger();

function processUser() {
    logger.info("Executing SQL: SELECT * FROM users WHERE id = 1");
    logger.debug("INSERT INTO users (name) VALUES ('test')");
}
'''
        with tempfile.NamedTemporaryFile(mode='w', suffix='.ts', delete=False) as f:
            f.write(ts_code)
            f.flush()
            try:
                parser = JavaScriptTreeSitterParser()
                result = parser.parse(Path(f.name))
                
                assert result["error"] is None
                orm = result.get("orm_evidence")
                assert orm is not None
                assert len(orm["models"]) == 0
                assert len(orm["raw_sql"]) == 0
            finally:
                os.unlink(f.name)

    def test_js_sql_in_comments(self):
        """SQL in JavaScript comments."""
        ts_code = '''
/*
 * SQL: SELECT * FROM users WHERE active = 1
 * UPDATE users SET last_login = NOW() WHERE id = ?
 */
function processUser() {
    // INSERT INTO audit_log VALUES (1, 'login')
    console.log("Processing");
}
'''
        with tempfile.NamedTemporaryFile(mode='w', suffix='.ts', delete=False) as f:
            f.write(ts_code)
            f.flush()
            try:
                parser = JavaScriptTreeSitterParser()
                result = parser.parse(Path(f.name))
                
                assert result["error"] is None
                orm = result.get("orm_evidence")
                assert orm is not None
                assert len(orm["models"]) == 0
                assert len(orm["raw_sql"]) == 0
            finally:
                os.unlink(f.name)

    def test_js_arbitrary_save_find(self):
        """Arbitrary .save() and .find() methods in JS."""
        ts_code = '''
class User {
    save() {
        console.log("Just a regular method");
    }
    
    find() {
        return this;
    }
    
    filter() {
        return [];
    }
}
'''
        with tempfile.NamedTemporaryFile(mode='w', suffix='.ts', delete=False) as f:
            f.write(ts_code)
            f.flush()
            try:
                parser = JavaScriptTreeSitterParser()
                result = parser.parse(Path(f.name))
                
                assert result["error"] is None
                orm = result.get("orm_evidence")
                assert orm is not None
                assert len(orm["models"]) == 0
                assert len(orm["repositories"]) == 0
            finally:
                os.unlink(f.name)

    def test_js_models_directory_alone(self):
        """Directory structure alone should not trigger detection."""
        ts_code = '''
// This is in a models/ directory but has no ORM
export class User {
    id: number;
    email: string;
}
'''
        with tempfile.NamedTemporaryFile(mode='w', suffix='.ts', delete=False) as f:
            f.write(ts_code)
            f.flush()
            try:
                parser = JavaScriptTreeSitterParser()
                result = parser.parse(Path(f.name))
                
                assert result["error"] is None
                orm = result.get("orm_evidence")
                assert orm is not None
                assert len(orm["models"]) == 0
                assert len(orm["repositories"]) == 0
            finally:
                os.unlink(f.name)

    def test_js_repository_directory_alone(self):
        """Repository directory structure alone."""
        ts_code = '''
// This is in a repositories/ directory but has no ORM
export class UserRepository {
    findAll() {
        return [];
    }
}
'''
        with tempfile.NamedTemporaryFile(mode='w', suffix='.ts', delete=False) as f:
            f.write(ts_code)
            f.flush()
            try:
                parser = JavaScriptTreeSitterParser()
                result = parser.parse(Path(f.name))
                
                assert result["error"] is None
                orm = result.get("orm_evidence")
                assert orm is not None
                assert len(orm["models"]) == 0
                assert len(orm["repositories"]) == 0
            finally:
                os.unlink(f.name)


class TestORMNegativeCrossLanguage:
    """Cross-language negative tests."""

    def test_java_annotation_like_names_no_orm(self):
        """Class with annotation-like names but no actual annotations."""
        java_code = '''
package com.example;

public class Entity {
    private String table;
    private String id;
    private String column;
    
    public Entity() {}
}
'''
        with tempfile.NamedTemporaryFile(mode='w', suffix='.java', delete=False) as f:
            f.write(java_code)
            f.flush()
            try:
                parser = JavaTreeSitterParser()
                result = parser.parse(Path(f.name))
                
                assert result["error"] is None
                orm = result.get("orm_evidence")
                assert orm is not None
                assert len(orm["models"]) == 0
            finally:
                os.unlink(f.name)

    def test_python_class_named_model(self):
        """Class named Model but no ORM."""
        python_code = '''
class Model:
    def __init__(self):
        self.id = 1
        self.name = "test"
'''
        with tempfile.NamedTemporaryFile(mode='w', suffix='.py', delete=False) as f:
            f.write(python_code)
            f.flush()
            try:
                parser = PythonParser()
                result = parser.parse(Path(f.name))
                
                assert result["error"] is None
                orm = result.get("orm_evidence")
                assert orm is not None
                assert len(orm["models"]) == 0
            finally:
                os.unlink(f.name)

    def test_js_class_named_entity(self):
        """Class named Entity but no ORM."""
        ts_code = '''
class Entity {
    id: number;
    constructor(id: number) {
        this.id = id;
    }
}
'''
        with tempfile.NamedTemporaryFile(mode='w', suffix='.ts', delete=False) as f:
            f.write(ts_code)
            f.flush()
            try:
                parser = JavaScriptTreeSitterParser()
                result = parser.parse(Path(f.name))
                
                assert result["error"] is None
                orm = result.get("orm_evidence")
                assert orm is not None
                assert len(orm["models"]) == 0
            finally:
                os.unlink(f.name)


if __name__ == "__main__":
    pytest.main([__file__, "-v"])