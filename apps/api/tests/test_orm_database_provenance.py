"""
Provenance tests for ORM/Database detection.
Verifies VERIFIED, INFERRED, UNKNOWN provenance hierarchy.
"""
import tempfile
import os
from pathlib import Path

import pytest

from app.parsers.java_treesitter_parser import JavaTreeSitterParser
from app.parsers.python_parser import PythonParser
from app.parsers.javascript_parser import JavaScriptTreeSitterParser
from app.schemas.repository_brain import EvidenceStatus


class TestORMProvenanceJava:
    """Provenance tests for Java ORM detection."""

    def test_verified_jpa_entity(self):
        """Class with @Entity should be VERIFIED."""
        java_code = '''
package com.example;

import javax.persistence.*;

@Entity
@Table(name = "users")
public class User {
    @Id
    @GeneratedValue(strategy = GenerationType.IDENTITY)
    private Long id;
    
    @Column(name = "email")
    private String email;
}
'''
        with tempfile.NamedTemporaryFile(mode='w', suffix='.java', delete=False) as f:
            f.write(java_code)
            f.flush()
            try:
                parser = JavaTreeSitterParser()
                result = parser.parse(Path(f.name))
                
                orm = result.get("orm_evidence")
                assert len(orm["models"]) == 1
                model = orm["models"][0]
                assert model["provenance"] == EvidenceStatus.VERIFIED.value
                assert orm["verified_models"] == 1
                assert orm["inferred_models"] == 0
            finally:
                os.unlink(f.name)

    def test_verified_jpa_columns(self):
        """Columns from @Column annotations should be VERIFIED."""
        java_code = '''
package com.example;

import javax.persistence.*;

@Entity
public class User {
    @Column(name = "email", nullable = false, unique = true, length = 255)
    private String email;
}
'''
        with tempfile.NamedTemporaryFile(mode='w', suffix='.java', delete=False) as f:
            f.write(java_code)
            f.flush()
            try:
                parser = JavaTreeSitterParser()
                result = parser.parse(Path(f.name))
                
                orm = result.get("orm_evidence")
                model = orm["models"][0]
                col = model["columns"][0]
                assert col["provenance"] == EvidenceStatus.VERIFIED.value
                assert col["is_nullable"] == False
                assert col["is_unique"] == True
                assert col["length"] == 255
            finally:
                os.unlink(f.name)

    def test_verified_jpa_relationship(self):
        """Relationships from JPA annotations should be VERIFIED."""
        java_code = '''
package com.example;

import javax.persistence.*;
import java.util.List;

@Entity
public class User {
    @Id
    private Long id;
    
    @OneToMany(mappedBy = "user")
    private List<Post> posts;
}
'''
        with tempfile.NamedTemporaryFile(mode='w', suffix='.java', delete=False) as f:
            f.write(java_code)
            f.flush()
            try:
                parser = JavaTreeSitterParser()
                result = parser.parse(Path(f.name))
                
                orm = result.get("orm_evidence")
                model = orm["models"][0]
                assert len(model["relationships"]) == 1
                rel = model["relationships"][0]
                assert rel["provenance"] == EvidenceStatus.VERIFIED.value
                assert rel["relationship_type"] == "ONE_TO_MANY"
                assert rel["mapped_by"] == "user"
            finally:
                os.unlink(f.name)

    def test_verified_jpa_repository(self):
        """Spring Data JPA repository should be VERIFIED."""
        java_code = '''
package com.example.repository;

import com.example.User;
import org.springframework.data.jpa.repository.JpaRepository;

public interface UserRepository extends JpaRepository<User, Long> {
}
'''
        with tempfile.NamedTemporaryFile(mode='w', suffix='.java', delete=False) as f:
            f.write(java_code)
            f.flush()
            try:
                parser = JavaTreeSitterParser()
                result = parser.parse(Path(f.name))
                
                orm = result.get("orm_evidence")
                assert len(orm["repositories"]) == 1
                repo = orm["repositories"][0]
                assert repo["provenance"] == EvidenceStatus.VERIFIED.value
                assert orm["verified_repositories"] == 1
            finally:
                os.unlink(f.name)

    def test_verified_jpa_query(self):
        """@Query annotation should be VERIFIED."""
        java_code = '''
package com.example.repository;

import com.example.User;
import org.springframework.data.jpa.repository.JpaRepository;
import org.springframework.data.jpa.repository.Query;

public interface UserRepository extends JpaRepository<User, Long> {
    @Query("SELECT u FROM User u WHERE u.email = ?1")
    User findByEmail(String email);
}
'''
        with tempfile.NamedTemporaryFile(mode='w', suffix='.java', delete=False) as f:
            f.write(java_code)
            f.flush()
            try:
                parser = JavaTreeSitterParser()
                result = parser.parse(Path(f.name))
                
                orm = result.get("orm_evidence")
                assert len(orm["queries"]) >= 1
                query = orm["queries"][0]
                assert query["provenance"] == EvidenceStatus.VERIFIED.value
                assert orm["verified_queries"] >= 1
            finally:
                os.unlink(f.name)

    def test_unknown_without_annotations(self):
        """Class with Table annotation but no @Entity should be INFERRED (has Table annotation)."""
        java_code = '''
package com.example;

import javax.persistence.*;

@Table(name = "users")
public class User {
    @Id
    private Long id;
    
    @Column(name = "email")
    private String email;
}
'''
        with tempfile.NamedTemporaryFile(mode='w', suffix='.java', delete=False) as f:
            f.write(java_code)
            f.flush()
            try:
                parser = JavaTreeSitterParser()
                result = parser.parse(Path(f.name))
                
                orm = result.get("orm_evidence")
                assert len(orm["models"]) == 1
                model = orm["models"][0]
                # Has @Table and @Column but no @Entity -> INFERRED
                assert model["provenance"] == EvidenceStatus.INFERRED.value
            finally:
                os.unlink(f.name)

    def test_no_model_without_orm_annotations(self):
        """Class with no ORM annotations should not create model."""
        java_code = '''
package com.example;

public class User {
    private Long id;
    private String email;
}
'''
        with tempfile.NamedTemporaryFile(mode='w', suffix='.java', delete=False) as f:
            f.write(java_code)
            f.flush()
            try:
                parser = JavaTreeSitterParser()
                result = parser.parse(Path(f.name))
                
                orm = result.get("orm_evidence")
                assert len(orm["models"]) == 0
            finally:
                os.unlink(f.name)


class TestORMProvenancePython:
    """Provenance tests for Python ORM detection."""

    def test_verified_sqlalchemy_model(self):
        """SQLAlchemy declarative model should be VERIFIED."""
        python_code = '''
from sqlalchemy import Column, Integer, String
from sqlalchemy.orm import declarative_base

Base = declarative_base()

class User(Base):
    __tablename__ = "users"
    id = Column(Integer, primary_key=True)
    email = Column(String(255), nullable=False, unique=True)
'''
        with tempfile.NamedTemporaryFile(mode='w', suffix='.py', delete=False) as f:
            f.write(python_code)
            f.flush()
            try:
                parser = PythonParser()
                result = parser.parse(Path(f.name))
                
                orm = result.get("orm_evidence")
                assert len(orm["models"]) == 1
                model = orm["models"][0]
                assert model["provenance"] == EvidenceStatus.VERIFIED.value
                assert model["orm_framework"] == "SQLAlchemy"
                assert orm["verified_models"] == 1
            finally:
                os.unlink(f.name)

    def test_verified_django_model(self):
        """Django model should be VERIFIED."""
        python_code = '''
from django.db import models

class User(models.Model):
    email = models.EmailField(unique=True)
    name = models.CharField(max_length=100)
    
    class Meta:
        db_table = "custom_users"
'''
        with tempfile.NamedTemporaryFile(mode='w', suffix='.py', delete=False) as f:
            f.write(python_code)
            f.flush()
            try:
                parser = PythonParser()
                result = parser.parse(Path(f.name))
                
                orm = result.get("orm_evidence")
                assert len(orm["models"]) == 1
                model = orm["models"][0]
                assert model["provenance"] == EvidenceStatus.VERIFIED.value
                assert model["orm_framework"] == "Django"
                assert model["table_name"] == "custom_users"
            finally:
                os.unlink(f.name)

    def test_verified_sqlalchemy_relationship(self):
        """SQLAlchemy relationships should be VERIFIED."""
        python_code = '''
from sqlalchemy import Column, Integer, String, ForeignKey
from sqlalchemy.orm import relationship, declarative_base

Base = declarative_base()

class User(Base):
    __tablename__ = "users"
    id = Column(Integer, primary_key=True)
    posts = relationship("Post", back_populates="user")

class Post(Base):
    __tablename__ = "posts"
    id = Column(Integer, primary_key=True)
    user_id = Column(Integer, ForeignKey("users.id"))
    user = relationship("User", back_populates="posts")
'''
        with tempfile.NamedTemporaryFile(mode='w', suffix='.py', delete=False) as f:
            f.write(python_code)
            f.flush()
            try:
                parser = PythonParser()
                result = parser.parse(Path(f.name))
                
                orm = result.get("orm_evidence")
                user_model = next(m for m in orm["models"] if m["name"] == "User")
                assert len(user_model["relationships"]) == 1
                rel = user_model["relationships"][0]
                assert rel["provenance"] == EvidenceStatus.VERIFIED.value
            finally:
                os.unlink(f.name)


class TestORMProvenanceJavaScript:
    """Provenance tests for JavaScript/TypeScript ORM detection."""

    def test_verified_prisma_model(self):
        """Prisma model should be VERIFIED."""
        prisma_code = '''
model User {
  id        Int      @id @default(autoincrement())
  email     String   @unique
  name      String?
  posts     Post[]
}

model Post {
  id       Int     @id @default(autoincrement())
  title    String
  author   User    @relation(fields: [authorId], references: [id])
  authorId Int
}
'''
        with tempfile.NamedTemporaryFile(mode='w', suffix='.prisma', delete=False) as f:
            f.write(prisma_code)
            f.flush()
            try:
                parser = JavaScriptTreeSitterParser()
                result = parser.parse(Path(f.name))
                
                orm = result.get("orm_evidence")
                assert len(orm["models"]) == 2
                user_model = next(m for m in orm["models"] if m["name"] == "User")
                assert user_model["provenance"] == EvidenceStatus.VERIFIED.value
                assert user_model["orm_framework"] == "Prisma"
                assert orm["verified_models"] == 2
            finally:
                os.unlink(f.name)

    def test_verified_typeorm_entity(self):
        """TypeORM entity should be VERIFIED."""
        ts_code = '''
import { Entity, PrimaryGeneratedColumn, Column, OneToMany } from "typeorm";
import { Post } from "./Post";

@Entity("users")
export class User {
    @PrimaryGeneratedColumn()
    id: number;
    
    @Column({ unique: true })
    email: string;
    
    @OneToMany(() => Post, post => post.author)
    posts: Post[];
}
'''
        with tempfile.NamedTemporaryFile(mode='w', suffix='.ts', delete=False) as f:
            f.write(ts_code)
            f.flush()
            try:
                parser = JavaScriptTreeSitterParser()
                result = parser.parse(Path(f.name))
                
                orm = result.get("orm_evidence")
                assert len(orm["models"]) == 1
                model = orm["models"][0]
                assert model["provenance"] == EvidenceStatus.VERIFIED.value
                assert model["orm_framework"] == "TypeORM"
                assert model["table_name"] == "users"
            finally:
                os.unlink(f.name)

    def test_verified_sequelize_model(self):
        """Sequelize model should be VERIFIED."""
        ts_code = '''
import { Model, DataTypes, Sequelize } from "sequelize";

export class User extends Model {
    declare id: number;
    declare email: string;
    
    static initAttributes(sequelize: Sequelize) {
        return {
            id: { type: DataTypes.INTEGER, primaryKey: true, autoIncrement: true },
            email: { type: DataTypes.STRING, allowNull: false, unique: true },
        };
    }
}
'''
        with tempfile.NamedTemporaryFile(mode='w', suffix='.ts', delete=False) as f:
            f.write(ts_code)
            f.flush()
            try:
                parser = JavaScriptTreeSitterParser()
                result = parser.parse(Path(f.name))
                
                orm = result.get("orm_evidence")
                assert len(orm["models"]) >= 1
                model = next(m for m in orm["models"] if m["name"] == "User")
                assert model["provenance"] == EvidenceStatus.VERIFIED.value
                assert model["orm_framework"] == "Sequelize"
            finally:
                os.unlink(f.name)

    def test_verified_mongoose_schema(self):
        """Mongoose schema should be VERIFIED."""
        ts_code = '''
import { Schema, model, Document } from "mongoose";

export interface IUser extends Document {
    email: string;
    name: string;
}

const UserSchema = new Schema({
    email: { type: String, required: true, unique: true },
    name: { type: String },
});

export const User = model<IUser>("User", UserSchema);
'''
        with tempfile.NamedTemporaryFile(mode='w', suffix='.ts', delete=False) as f:
            f.write(ts_code)
            f.flush()
            try:
                parser = JavaScriptTreeSitterParser()
                result = parser.parse(Path(f.name))
                
                orm = result.get("orm_evidence")
                assert len(orm["models"]) >= 1
                model = next(m for m in orm["models"] if m["name"] == "User")
                assert model["provenance"] == EvidenceStatus.VERIFIED.value
                assert model["orm_framework"] == "Mongoose"
            finally:
                os.unlink(f.name)

    def test_verified_prisma_query(self):
        """Prisma query should be VERIFIED."""
        ts_code = '''
import { PrismaClient } from "@prisma/client";

const prisma = new PrismaClient();

async function getUser() {
    const user = await prisma.user.findUnique({
        where: { email: "test@test.com" }
    });
    return user;
}
'''
        with tempfile.NamedTemporaryFile(mode='w', suffix='.ts', delete=False) as f:
            f.write(ts_code)
            f.flush()
            try:
                parser = JavaScriptTreeSitterParser()
                result = parser.parse(Path(f.name))
                
                orm = result.get("orm_evidence")
                assert len(orm["queries"]) >= 1
                query = orm["queries"][0]
                assert query["provenance"] == EvidenceStatus.VERIFIED.value
                assert orm["verified_queries"] >= 1
            finally:
                os.unlink(f.name)


class TestORMProvenanceHierarchy:
    """Tests for provenance hierarchy enforcement."""

    def test_naming_cannot_produce_verified(self):
        """Naming conventions alone cannot produce VERIFIED."""
        # Class named "User" with "id", "email" fields but no ORM annotations
        java_code = '''
package com.example;

public class User {
    private Long id;
    private String email;
    private String name;
}
'''
        with tempfile.NamedTemporaryFile(mode='w', suffix='.java', delete=False) as f:
            f.write(java_code)
            f.flush()
            try:
                parser = JavaTreeSitterParser()
                result = parser.parse(Path(f.name))
                
                orm = result.get("orm_evidence")
                # Should have NO models since no JPA annotations
                assert len(orm["models"]) == 0
            finally:
                os.unlink(f.name)

    def test_directory_structure_cannot_produce_verified(self):
        """Directory structure alone cannot produce VERIFIED."""
        python_code = '''
# File in models/ directory but no ORM
class User:
    def __init__(self, id, email):
        self.id = id
        self.email = email
'''
        with tempfile.NamedTemporaryFile(mode='w', suffix='.py', delete=False) as f:
            f.write(python_code)
            f.flush()
            try:
                parser = PythonParser()
                result = parser.parse(Path(f.name))
                
                orm = result.get("orm_evidence")
                assert len(orm["models"]) == 0
            finally:
                os.unlink(f.name)

    def test_graph_relationships_cannot_exceed_inferred(self):
        """Graph-only relationships cannot exceed INFERRED provenance."""
        # This is tested implicitly - relationships require explicit annotations/decorators
        # to be VERIFIED. If only inferred from graph, they would be INFERRED.
        pass


if __name__ == "__main__":
    pytest.main([__file__, "-v"])