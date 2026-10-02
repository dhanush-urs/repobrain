"""
Tests for ORM/Database detection across all supported languages.
"""
import tempfile
import os
from pathlib import Path

import pytest

from app.parsers.java_treesitter_parser import JavaTreeSitterParser
from app.parsers.python_parser import PythonParser
from app.parsers.javascript_parser import JavaScriptTreeSitterParser


class TestORMJavaDetection:
    """Test JPA/Hibernate ORM detection in Java."""
    
    def test_jpa_entity_detection(self):
        """Test detection of JPA @Entity with columns and relationships."""
        java_code = '''
package com.example;

import javax.persistence.*;
import java.util.List;

@Entity
@Table(name = "users")
public class User {
    @Id
    @GeneratedValue(strategy = GenerationType.IDENTITY)
    private Long id;
    
    @Column(name = "email", nullable = false, unique = true)
    private String email;
    
    @Column(name = "name")
    private String name;
    
    @OneToMany(mappedBy = "user", cascade = CascadeType.ALL)
    private List<Post> posts;
}
'''
        with tempfile.NamedTemporaryFile(mode='w', suffix='.java', delete=False) as f:
            f.write(java_code)
            f.flush()
            try:
                parser = JavaTreeSitterParser()
                result = parser.parse(Path(f.name))
                
                assert result["error"] is None
                assert "orm_evidence" in result
                assert result["orm_evidence"] is not None
                
                orm = result["orm_evidence"]
                assert len(orm["models"]) == 1
                model = orm["models"][0]
                assert model["name"] == "User"
                assert model["orm_framework"] == "JPA"
                assert model["table_name"] == "users"
                assert model["provenance"] == "VERIFIED"
                assert len(model["columns"]) >= 3  # id, email, name
                assert len(model["relationships"]) >= 1
                assert model["primary_keys"] == ["id"]
            finally:
                os.unlink(f.name)
    
    def test_jpa_repository_detection(self):
        """Test detection of Spring Data JPA repository interfaces."""
        java_code = '''
package com.example.repository;

import com.example.User;
import org.springframework.data.jpa.repository.JpaRepository;

public interface UserRepository extends JpaRepository<User, Long> {
    User findByEmail(String email);
}
'''
        with tempfile.NamedTemporaryFile(mode='w', suffix='.java', delete=False) as f:
            f.write(java_code)
            f.flush()
            try:
                parser = JavaTreeSitterParser()
                result = parser.parse(Path(f.name))
                
                assert result["error"] is None
                assert "orm_evidence" in result
                
                orm = result["orm_evidence"]
                assert len(orm["repositories"]) == 1
                repo = orm["repositories"][0]
                assert repo["name"] == "UserRepository"
                assert repo["orm_framework"] == "JPA"
                assert repo["repository_type"] == "JpaRepository"
                assert repo["entity_name"] == "User"
            finally:
                os.unlink(f.name)


class TestORMPythonDetection:
    """Test SQLAlchemy/Django ORM detection in Python."""
    
    def test_sqlalchemy_model_detection(self):
        """Test detection of SQLAlchemy declarative models."""
        python_code = '''
from sqlalchemy import Column, Integer, String, ForeignKey
from sqlalchemy.orm import relationship, declarative_base

Base = declarative_base()

class User(Base):
    __tablename__ = "users"
    
    id = Column(Integer, primary_key=True)
    email = Column(String(255), nullable=False, unique=True)
    name = Column(String(100))
    
    posts = relationship("Post", back_populates="user")
'''
        with tempfile.NamedTemporaryFile(mode='w', suffix='.py', delete=False) as f:
            f.write(python_code)
            f.flush()
            try:
                parser = PythonParser()
                result = parser.parse(Path(f.name))
                
                assert result["error"] is None
                assert "orm_evidence" in result
                assert result["orm_evidence"] is not None
                
                orm = result["orm_evidence"]
                assert len(orm["models"]) == 1
                model = orm["models"][0]
                assert model["name"] == "User"
                assert model["orm_framework"] == "SQLAlchemy"
                assert model["table_name"] == "users"
                assert model["provenance"] == "VERIFIED"
                assert len(model["columns"]) >= 3
                assert "id" in model["primary_keys"]
            finally:
                os.unlink(f.name)
    
    def test_django_model_detection(self):
        """Test detection of Django models."""
        python_code = '''
from django.db import models

class User(models.Model):
    email = models.EmailField(unique=True)
    name = models.CharField(max_length=100)
    created_at = models.DateTimeField(auto_now_add=True)
    
    class Meta:
        db_table = "custom_users"
'''
        with tempfile.NamedTemporaryFile(mode='w', suffix='.py', delete=False) as f:
            f.write(python_code)
            f.flush()
            try:
                parser = PythonParser()
                result = parser.parse(Path(f.name))
                
                assert result["error"] is None
                assert "orm_evidence" in result
                
                orm = result["orm_evidence"]
                assert len(orm["models"]) == 1
                model = orm["models"][0]
                assert model["name"] == "User"
                assert model["orm_framework"] == "Django"
                assert model["table_name"] == "custom_users"
                assert model["provenance"] == "VERIFIED"
                assert len(model["columns"]) >= 3
            finally:
                os.unlink(f.name)


class TestORMJavaScriptDetection:
    """Test Prisma/TypeORM/Sequelize/Mongoose ORM detection in JavaScript/TypeScript."""
    
    def test_prisma_schema_detection(self):
        """Test detection of Prisma models from schema.prisma."""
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
                
                assert result["error"] is None
                assert "orm_evidence" in result
                assert result["orm_evidence"] is not None
                
                orm = result["orm_evidence"]
                assert len(orm["models"]) == 2
                model_names = {m["name"] for m in orm["models"]}
                assert model_names == {"User", "Post"}
                
                user_model = next(m for m in orm["models"] if m["name"] == "User")
                assert user_model["orm_framework"] == "Prisma"
                assert user_model["provenance"] == "VERIFIED"
                assert "id" in user_model["primary_keys"]
                assert len(user_model["relationships"]) >= 1
            finally:
                os.unlink(f.name)
    
    def test_typeorm_entity_detection(self):
        """Test detection of TypeORM entities."""
        ts_code = '''
import { Entity, PrimaryGeneratedColumn, Column, OneToMany } from "typeorm";
import { Post } from "./Post";

@Entity("users")
export class User {
    @PrimaryGeneratedColumn()
    id: number;
    
    @Column({ unique: true })
    email: string;
    
    @Column({ nullable: true })
    name: string;
    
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
                
                assert result["error"] is None
                assert "orm_evidence" in result
                
                orm = result["orm_evidence"]
                assert len(orm["models"]) >= 1
                model = orm["models"][0]
                assert model["name"] == "User"
                assert model["orm_framework"] == "TypeORM"
                assert model["provenance"] == "VERIFIED"
            finally:
                os.unlink(f.name)
    
    def test_sequelize_model_detection(self):
        """Test detection of Sequelize models."""
        ts_code = '''
import { Model, DataTypes, Sequelize } from "sequelize";

export class User extends Model {
    declare id: number;
    declare email: string;
    declare name: string;
    
    static initAttributes(sequelize: Sequelize) {
        return {
            id: { type: DataTypes.INTEGER, primaryKey: true, autoIncrement: true },
            email: { type: DataTypes.STRING, allowNull: false, unique: true },
            name: { type: DataTypes.STRING },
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
                
                assert result["error"] is None
                assert "orm_evidence" in result
                
                orm = result["orm_evidence"]
                assert len(orm["models"]) >= 1
                model = orm["models"][0]
                assert model["name"] == "User"
                assert model["orm_framework"] == "Sequelize"
            finally:
                os.unlink(f.name)
    
    def test_mongoose_schema_detection(self):
        """Test detection of Mongoose schemas."""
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
                
                assert result["error"] is None
                assert "orm_evidence" in result
                
                orm = result["orm_evidence"]
                assert len(orm["models"]) >= 1
                model = orm["models"][0]
                assert model["name"] == "User"
                assert model["orm_framework"] == "Mongoose"
            finally:
                os.unlink(f.name)


class TestORMIntegration:
    """Test ORM evidence integration with graph."""
    
    def test_orm_evidence_in_parse_result(self):
        """Test that ORM evidence is included in parse results."""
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
                
                assert "orm_evidence" in result
                assert result["orm_evidence"] is not None
                orm = result["orm_evidence"]
                assert "models" in orm
                assert "repositories" in orm
                assert "database_clients" in orm
                assert "queries" in orm
                assert "raw_sql" in orm
                assert "database_engines" in orm
                assert "relationships" in orm
                assert "verified_models" in orm
                assert "inferred_models" in orm
                assert "unknown_models" in orm
            finally:
                os.unlink(f.name)


if __name__ == "__main__":
    pytest.main([__file__, "-v"])