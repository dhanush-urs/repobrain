import re

with open("apps/api/app/services/ask_repo_pipeline.py", "r") as f:
    code = f.read()

# Replace _classify_intents
new_classify = """
    def _classify_intents(self, query: str) -> List[str]:
        q = query.lower()
        intents = []
        if any(x in q for x in ["what does this repository", "what is this repo", "what is this project", "give me an overview", "how is this project structured"]):
            intents.append("repository_summary")
        if any(x in q for x in ["architecture", "components", "entry point", "data flow"]):
            intents.append("architecture")
        if any(x in q for x in ["where is", "how does", "which function", "what does this function", "implemented"]):
            intents.append("code")
        if any(x in q for x in ["depends on", "break", "blast radius"]):
            intents.append("dependency")
        if any(x in q for x in ["environment variables", "docker", "configured", "package manager", "config"]):
            intents.append("configuration")
        if any(x in q for x in ["api", "endpoint", "get ", "post ", "put ", "delete ", "route", "controller", "rest", "graphql", "service", "external"]):
            intents.append("api")
        if any(x in q for x in ["database", "db", "storage", "sql", "mongo", "redis", "postgres", "mysql"]):
            intents.append("database")
        if any(x in q for x in ["framework", "library", "react", "next", "vue", "fastapi", "django", "express", "spring", "rails"]):
            intents.append("framework")
        if any(x in q for x in ["ai", "model", "llm", "gemini", "openai", "claude", "anthropic", "gpt"]):
            intents.append("ai_model")
        if any(x in q for x in ["fail", "error", "bug", "missing"]):
            intents.append("debugging")
        if any(x in q for x in ["test"]):
            intents.append("testing")
            
        if not intents:
            intents.append("general")
        return intents
"""
code = re.sub(r'    def _classify_intents\(self, query: str\) -> List\[str\]:.*?return intents\n', new_classify[1:], code, flags=re.DOTALL)

# Replace _get_deterministic_metadata
new_meta = """
    def _get_deterministic_metadata(self, repo_id: str) -> List[Evidence]:
        evidence = []
        from app.db.models.repo_intelligence import RepoIntelligence
        intel = self.db.execute(select(RepoIntelligence).where(RepoIntelligence.repository_id == repo_id)).scalar_one_or_none()
        
        if intel:
            if intel.frameworks:
                evidence.append(Evidence(source="metadata", file="[Frameworks]", content=f"Frameworks: {intel.frameworks}", retrieval_method="metadata", score=1.0))
            if intel.db_summary:
                evidence.append(Evidence(source="metadata", file="[Database]", content=f"Database: {intel.db_summary}", retrieval_method="metadata", score=1.0))
            if intel.api_routes_summary:
                evidence.append(Evidence(source="metadata", file="[APIs]", content=f"APIs: {intel.api_routes_summary}", retrieval_method="metadata", score=1.0))
            if intel.architecture_summary_text:
                evidence.append(Evidence(source="metadata", file="[Architecture]", content=f"Architecture: {intel.architecture_summary_text}", retrieval_method="metadata", score=1.0))
            if intel.build_tools:
                evidence.append(Evidence(source="metadata", file="[Build Tools]", content=f"Build Tools: {intel.build_tools}", retrieval_method="metadata", score=1.0))

        # Find README, package.json, requirements.txt, Dockerfile
        important_paths = [
            "readme", "package.json", "requirements.txt", 
            "dockerfile", "docker-compose", ".env.example",
            "pyproject.toml", "pom.xml", "build.gradle",
            "cargo.toml", "go.mod", "makefile"
        ]
        
        files_query = select(File).where(File.repository_id == repo_id)
        all_files = self.db.execute(files_query).scalars().all()
        
        added = 0
        for f in all_files:
            if added >= 5:
                break
            f_lower = f.path.lower()
            if any(p in f_lower for p in important_paths):
                content = f.content or ""
                if len(content) > 1500:
                    content = content[:1500] + "... (truncated)"
                evidence.append(Evidence(
                    source="metadata",
                    file=f.path,
                    content=content,
                    retrieval_method="metadata",
                    score=0.9
                ))
                added += 1
                
        repo_service = RepositoryService(self.db)
        repo = repo_service.get_repository(repo_id)
        if repo:
            repo_info = f"Repository Name: {repo.name}\\n"
            evidence.append(Evidence(
                source="metadata",
                file="[Repository Meta]",
                content=repo_info,
                retrieval_method="metadata",
                score=1.0
            ))
            
        return evidence
"""
code = re.sub(r'    def _get_deterministic_metadata\(self, repo_id: str\) -> List\[Evidence\]:.*?return evidence\n', new_meta[1:], code, flags=re.DOTALL)

with open("apps/api/app/services/ask_repo_pipeline.py", "w") as f:
    f.write(code)
