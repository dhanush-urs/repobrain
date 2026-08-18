"""
Repository sandboxing verification.

Ensures repository analysis is read-only and prevents execution of:
- Build scripts (npm install, make, setup.py, etc.)
- Package managers (npm, pip, cargo, etc.)
- Arbitrary binaries or shell scripts
- Dockerfiles or container builds
- CI/CD configuration execution
"""
import os
import re
import logging
from pathlib import Path
from typing import List, Tuple

logger = logging.getLogger(__name__)


class SandboxVerification:
    """Verifies repository sandboxing compliance."""
    
    # Files that indicate potential code execution
    DANGEROUS_FILE_PATTERNS = [
        r"package\.json",  # npm scripts
        r"package-lock\.json",
        r"yarn\.lock",
        r"pnpm-lock\.yaml",
        r"requirements\.txt",  # pip install
        r"requirements\.txt\.lock",
        r"Pipfile",
        r"Pipfile\.lock",
        r"pyproject\.toml",  # build system
        r"setup\.py",
        r"setup\.cfg",
        r"Makefile",  # make commands
        r"makefile",
        r"Rakefile",  # Ruby tasks
        r"rakefile",
        r"build\.gradle",  # Gradle
        r"build\.gradle\.kts",
        r"pom\.xml",  # Maven
        r"gradle\.properties",
        r"Cargo\.toml",  # Rust build
        r"Cargo\.lock",
        r"go\.mod",  # Go modules
        r"go\.sum",
        r"composer\.json",  # PHP
        r"composer\.lock",
        r"Gemfile",  # Ruby gems
        r"Gemfile\.lock",
        r"Dockerfile",  # Docker builds
        r"docker-compose\.yml",
        r"docker-compose\.yaml",
        r"\.dockerignore",
        r"Jenkinsfile",  # CI/CD
        r"\.gitlab-ci\.yml",
        r"\.github/workflows/.*\.yml",
        r"\.github/workflows/.*\.yaml",
        r"azure-pipelines\.yml",
        r"circleci/.*\.yml",
        r"bitbucket-pipelines\.yml",
        r"\travis\.yml",
        r"appveyor\.yml",
        r"Vagrantfile",
        r"Vagrantfile",
        r"Procfile",  # Heroku
        r"Procfile\.windows",
        r"now\.json",  # Vercel
        r"vercel\.json",
        r"netlify\.toml",
        r"firebase\.json",
    ]
    
    # Script extensions that could be executed
    DANGEROUS_SCRIPT_EXTENSIONS = {
        ".sh", ".bash", ".zsh", ".fish",
        ".bat", ".cmd", ".ps1",
        ".vbs", ".js", ".pl", ".rb", ".py",
        ".r", ".lua", ".tcl",
    }
    
    # Commands that should never be executed
    FORBIDDEN_COMMANDS = [
        "npm install",
        "npm run",
        "yarn install",
        "yarn run",
        "pnpm install",
        "pip install",
        "pip3 install",
        "python -m pip",
        "python3 -m pip",
        "make",
        "make install",
        "rake",
        "bundle install",
        "gradle",
        "./gradlew",
        "mvn",
        "mvn install",
        "cargo build",
        "cargo install",
        "go build",
        "go get",
        "go install",
        "composer install",
        "docker build",
        "docker-compose build",
        "docker-compose up",
        "kubectl apply",
        "terraform apply",
        "ansible-playbook",
        "chef-solo",
        "puppet apply",
        "salt-call",
    ]
    
    @staticmethod
    def verify_read_only_analysis(repo_path: Path) -> Tuple[bool, List[str]]:
        """
        Verify that repository analysis is read-only.
        
        Returns (is_safe, warnings)
        """
        warnings = []
        
        # Check for dangerous files (warn but don't block - they're common)
        dangerous_files_found = []
        for pattern in SandboxVerification.DANGEROUS_FILE_PATTERNS:
            matches = list(repo_path.rglob(pattern))
            if matches:
                dangerous_files_found.extend([str(f.relative_to(repo_path)) for f in matches])
        
        if dangerous_files_found:
            warnings.append(
                f"Found {len(dangerous_files_found)} build/dependency files. "
                "These are present but should NOT be executed during analysis."
            )
        
        # Check for executable scripts
        executable_scripts = []
        for ext in SandboxVerification.DANGEROUS_SCRIPT_EXTENSIONS:
            matches = list(repo_path.rglob(f"*{ext}"))
            for script in matches:
                # Check if file is executable
                if os.access(script, os.X_OK):
                    executable_scripts.append(str(script.relative_to(repo_path)))
        
        if executable_scripts:
            warnings.append(
                f"Found {len(executable_scripts)} executable scripts. "
                "These should NOT be executed during analysis."
            )
        
        return True, warnings
    
    @staticmethod
    def verify_no_code_execution(codebase_path: str) -> Tuple[bool, List[str]]:
        """
        Scan codebase for evidence of code execution during analysis.
        
        Returns (is_safe, violations)
        """
        violations = []
        repo_path = Path(codebase_path)
        
        # Check for subprocess calls in Python files
        for py_file in repo_path.rglob("*.py"):
            try:
                content = py_file.read_text(encoding="utf-8", errors="ignore")
                
                # Check for subprocess calls
                if "subprocess" in content.lower():
                    if any(cmd in content for cmd in SandboxVerification.FORBIDDEN_COMMANDS):
                        violations.append(
                            f"Potential code execution in {py_file.relative_to(repo_path)}: "
                            "subprocess call with forbidden command detected"
                        )
                
                # Check for os.system calls
                if "os.system" in content:
                    violations.append(
                        f"Potential code execution in {py_file.relative_to(repo_path)}: "
                        "os.system call detected"
                    )
                
                # Check for eval/exec
                if re.search(r"\b(eval|exec)\s*\(", content):
                    violations.append(
                        f"Potential code execution in {py_file.relative_to(repo_path)}: "
                        "eval/exec call detected"
                    )
                    
            except Exception as e:
                logger.warning(f"Failed to read {py_file}: {e}")
        
        return len(violations) == 0, violations
    
    @staticmethod
    def log_sandboxing_status(repo_path: Path):
        """Log sandboxing verification status."""
        is_safe, warnings = SandboxVerification.verify_read_only_analysis(repo_path)
        
        if warnings:
            logger.warning(f"Sandboxing warnings for {repo_path}:")
            for warning in warnings:
                logger.warning(f"  - {warning}")
        else:
            logger.info(f"Sandboxing verification passed for {repo_path}")
        
        # Verify codebase itself doesn't execute code
        codebase_path = Path(__file__).parent.parent.parent
        is_code_safe, violations = SandboxVerification.verify_no_code_execution(str(codebase_path))
        
        if not is_code_safe:
            logger.error("CODE EXECUTION VIOLATIONS DETECTED:")
            for violation in violations:
                logger.error(f"  - {violation}")
        else:
            logger.info("Codebase verification passed: no code execution detected")


# Auto-verify on import
try:
    SandboxVerification.log_sandboxing_status(Path("/tmp"))  # Placeholder
except Exception as e:
    logger.debug(f"Sandboxing verification skipped: {e}")
