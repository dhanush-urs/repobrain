"""
git_utils.py — safe, non-interactive git clone helpers.

Design goals:
- Public HTTPS repos clone with zero credentials and zero prompts.
- Private repos use GITHUB_TOKEN when configured (injected into the URL,
  never logged).
- All git operations run with GIT_TERMINAL_PROMPT=0 so git never hangs
  waiting for interactive input in a container.
- If a clone fails due to auth, a clear ValueError is raised with an
  actionable message rather than a raw git stderr blob.
"""

import logging
import os
import re
import shutil
import subprocess
from pathlib import Path
from urllib.parse import urlparse, urlunparse

from git import GitCommandError, Repo

from app.core.config import get_settings

_git_logger = logging.getLogger(__name__)

settings = get_settings()


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _validate_public_network_host(hostname: str) -> None:
    """Reject loopback, private, link-local, metadata, and reserved IPs to mitigate SSRF."""
    import ipaddress
    import socket

    if os.getenv("REPOBRAIN_ALLOW_PRIVATE_GIT", "").lower() in ("1", "true", "yes"):
        return
    h = (hostname or "").strip().lower()
    if h in ("localhost", "metadata.google.internal"):
        raise ValueError("Repository URL points to a disallowed internal host.")
    try:
        ip_literal = ipaddress.ip_address(h)
        if not ip_literal.is_global:
            raise ValueError("Repository URL points to a disallowed non-public IP address.")
        return
    except ValueError as exc:
        if "disallowed" in str(exc):
            raise
    try:
        infos = socket.getaddrinfo(h, None, proto=socket.IPPROTO_TCP)
    except OSError:
        # Let git handle DNS failure gracefully as a clone error
        return
    for info in infos:
        addr = info[4][0]
        try:
            ip = ipaddress.ip_address(addr)
            if not ip.is_global:
                raise ValueError("Repository URL resolves to a disallowed non-public IP address.")
        except ValueError as exc:
            if "disallowed" in str(exc):
                raise


def _check_cloned_repo_size(target_path: Path) -> None:
    """Enforce maximum cloned working-tree size to guard against disk exhaustion."""
    max_mb = int(os.getenv("REPOBRAIN_MAX_CLONE_MB", "500"))
    max_bytes = max_mb * 1024 * 1024
    total = 0
    for root, dirs, files in os.walk(target_path):
        if ".git" in dirs:
            dirs.remove(".git")
        for fn in files:
            try:
                total += (Path(root) / fn).stat().st_size
            except OSError:
                continue
            if total > max_bytes:
                shutil.rmtree(target_path, ignore_errors=True)
                raise ValueError(f"Repository exceeds maximum allowed size of {max_mb} MB.")


def _non_interactive_env() -> dict[str, str]:
    """
    Return an environment dict that prevents git from ever prompting for
    credentials.  We start from the current process env so that PATH,
    HOME, etc. are inherited, then override the credential-related keys.
    """
    env = os.environ.copy()
    # Disable all interactive prompts — the single most important flag.
    env["GIT_TERMINAL_PROMPT"] = "0"
    # Use a no-op askpass so git never blocks waiting for a password.
    env["GIT_ASKPASS"] = "true"
    env["SSH_ASKPASS"] = "true"
    # Prevent file:// or ext:: protocol redirects during clone
    env["GIT_ALLOW_PROTOCOL"] = "https:http"
    # Prevent HTTP 301/302 redirects from bypassing SSRF host validation
    env["GIT_CONFIG_COUNT"] = "1"
    env["GIT_CONFIG_KEY_0"] = "http.followRedirects"
    env["GIT_CONFIG_VALUE_0"] = "false"
    return env


def _build_clone_url(repo_url: str) -> str:
    """
    Construct the URL that will actually be passed to git clone.

    Rules:
    - Always use HTTPS (we don't support SSH here).
    - If GITHUB_TOKEN is set, embed it as  https://token@github.com/...
      so the clone is authenticated without any interactive prompt.
    - If no token, return the plain URL — public repos work fine without one.
    - Never log the token; callers should log _safe_url() instead.
    - Raises ValueError for URLs that do not use http/https scheme.
    """
    token = (settings.GITHUB_TOKEN or "").strip()

    # Normalise: strip leading/trailing whitespace and trailing slash
    url = repo_url.strip().rstrip("/")
    if not url or url.startswith("-"):
        raise ValueError("Invalid repository URL.")
    parsed = urlparse(url)

    # Reject non-HTTP(S) schemes, missing hostnames, or embedded credentials
    if parsed.scheme not in ("http", "https") or not parsed.hostname:
        raise ValueError(
            f"Invalid repository URL scheme '{parsed.scheme}': only http/https URLs are supported."
        )
    if parsed.username or parsed.password:
        raise ValueError("Repository URLs must not contain embedded credentials.")
    _validate_public_network_host(parsed.hostname)

    # Only inject token for github.com HTTPS URLs
    if token and parsed.scheme in ("http", "https") and "github.com" in (parsed.netloc or ""):
        # Build  https://<token>@github.com/owner/repo[.git]
        netloc_with_token = f"{token}@{parsed.hostname}"
        if parsed.port:
            netloc_with_token += f":{parsed.port}"
        return urlunparse(parsed._replace(netloc=netloc_with_token))

    return url


def _safe_url(repo_url: str) -> str:
    """Return a version of the URL safe to log (token redacted)."""
    return re.sub(r"https://[^@]+@", "https://***@", repo_url)


def _verify_working_tree(target_path: Path) -> None:
    """
    Verify that the clone produced a populated working tree.

    GitHub CDN can return HTTP 408 on blob fetches when --filter=blob:none
    is used. In that case git reports "Clone succeeded, but checkout failed"
    and leaves the working tree empty while .git is present.

    This check counts visible files in the root (excluding .git) and raises
    ValueError if none are found, converting the silent failure into a
    proper exception that the pipeline can handle.
    """
    try:
        visible = [
            f for f in target_path.iterdir()
            if not f.name.startswith(".")
        ]
        if not visible:
            raise ValueError(
                "Clone succeeded but working tree is empty — checkout failed. "
                "The repository may be very large or GitHub CDN returned a timeout. "
                "Retry will attempt a full shallow clone."
            )
    except ValueError:
        raise
    except Exception as e:
        # If we can't iterate the directory, treat as empty
        raise ValueError(f"Could not verify working tree at {target_path}: {e}") from e


def _classify_clone_error(exc: GitCommandError | str, repo_url: str) -> str:
    """
    Translate a raw GitCommandError (or stderr string) into a concise,
    user-facing error category string.  Never includes tokens or raw git internals.
    Checks not_found BEFORE auth because GitHub emits:
      'remote: Repository not found.\nfatal: Authentication failed ...'
    """
    stderr = str(exc).lower()

    if any(kw in stderr for kw in (
        "repository not found",
        "no such repository",
        "does not exist",
        "404",
        "not found",
    )):
        return (
            f"Repository not found — {_safe_url(repo_url)} does not exist or is private. "
            "Check the URL and ensure GITHUB_TOKEN is set if the repository is private."
        )

    if any(kw in stderr for kw in (
        "terminal prompts disabled",
        "could not read username",
        "authentication failed",
        "invalid username or password",
        "bad credentials",
        "401",
        "403",
    )):
        return (
            f"Authentication required — the repository at {_safe_url(repo_url)} "
            "is private or requires a token. "
            "Set GITHUB_TOKEN in your .env file to a valid GitHub personal access token "
            "(Settings → Developer settings → Personal access tokens → repo scope)."
        )

    if "permission denied" in stderr or "access denied" in stderr:
        return (
            f"Permission denied accessing {_safe_url(repo_url)}. "
            "Ensure GITHUB_TOKEN has the 'repo' scope."
        )

    if any(kw in stderr for kw in ("could not resolve host", "name or service not known", "nodename nor servname")):
        return (
            f"Repository host could not be resolved for {_safe_url(repo_url)}. "
            "Check the repository URL for typos."
        )

    if any(kw in stderr for kw in ("could not resolve", "unable to connect", "network", "timeout", "timed out")):
        return (
            f"Network error accessing {_safe_url(repo_url)}. "
            "Check your internet connection and that the URL is reachable."
        )

    if "destination path" in stderr and "already exists" in stderr:
        return (
            f"Clone destination already exists and is not empty. "
            "This is a bug — please report it."
        )

    # Fallback: include the raw stderr but strip any token-like strings
    safe_stderr = re.sub(r"https://[^@\s]+@", "https://***@", str(exc))
    return f"Git operation failed: {safe_stderr}"


_VALID_BRANCH_RE = re.compile(r"^[A-Za-z0-9._/\-]+$")


def resolve_default_branch(repo_url: str, timeout_s: int = 15) -> str:
    """
    Safely resolve a remote Git repository's default branch via `git ls-remote --symref`.
    - Validates URL / SSRF / credentials via `_build_clone_url()`.
    - Uses `shell=False`, `--` separator, non-interactive env, redirect disabled, bounded timeout.
    - Never silently falls back to 'main' when remote HEAD cannot be resolved.
    """
    clone_url = _build_clone_url(repo_url)
    env = _non_interactive_env()
    try:
        proc = subprocess.run(
            ["git", "ls-remote", "--symref", "--", clone_url, "HEAD"],
            env=env,
            capture_output=True,
            text=True,
            timeout=timeout_s,
            shell=False,
            check=False,
        )
    except subprocess.TimeoutExpired as exc:
        raise ValueError(
            f"Timed out resolving default branch for {_safe_url(repo_url)} after {timeout_s}s."
        ) from exc
    except OSError as exc:
        raise ValueError(
            f"Unable to run Git to resolve default branch for {_safe_url(repo_url)}."
        ) from exc

    if proc.returncode != 0:
        raise ValueError(_classify_clone_error(proc.stderr or proc.stdout or f"exit {proc.returncode}", repo_url))

    for line in (proc.stdout or "").splitlines():
        m = re.match(r"^ref:\s+refs/heads/([^\s\t]+)\s+HEAD$", line.strip())
        if m:
            branch = m.group(1).strip()
            if (
                not branch
                or branch.startswith("-")
                or ".." in branch
                or "\x00" in branch
                or not _VALID_BRANCH_RE.match(branch)
            ):
                raise ValueError(
                    f"Remote repository {_safe_url(repo_url)} reported an invalid default branch name."
                )
            return branch

    raise ValueError(
        f"Could not determine default branch for {_safe_url(repo_url)}: remote HEAD symbolic ref was not advertised."
    )


# ---------------------------------------------------------------------------
# Path helper
# ---------------------------------------------------------------------------

def build_repo_local_path(repository_id: str) -> Path:
    base_path = Path(settings.REPO_STORAGE_ROOT)
    base_path.mkdir(parents=True, exist_ok=True)
    return base_path / repository_id


# ---------------------------------------------------------------------------
# Main clone entry point
# ---------------------------------------------------------------------------

def clone_repository(
    repo_url: str,
    repository_id: str,
    branch: str | None = None,
) -> tuple[Path, str]:
    """
    Clone (or re-use) a repository at *repo_url* into a deterministic local
    path derived from *repository_id*.

    Returns (local_path, commit_sha).

    Raises:
        ValueError — with a clear, user-facing message on any clone failure.
    """
    target_path = build_repo_local_path(repository_id)
    clone_url = _build_clone_url(repo_url)
    env = _non_interactive_env()

    # ------------------------------------------------------------------
    # If the directory already exists, try to reuse / repair it.
    # ------------------------------------------------------------------
    if target_path.exists():
        if (target_path / ".git").exists():
            _fetch_ok = False
            try:
                repo = Repo(target_path)
                repo.remotes.origin.fetch("--all", "--prune", env=env)
                _fetch_ok = True
            except Exception:
                pass

            if not _fetch_ok:
                # Corrupted or stale .git — wipe entirely and re-clone.
                shutil.rmtree(target_path, ignore_errors=True)
                target_path.mkdir(parents=True, exist_ok=True)
            else:
                # Fetch succeeded — reset working tree to match origin.
                try:
                    repo.git.reset("--hard", "FETCH_HEAD")
                    repo.git.clean("-fdx")
                except Exception:
                    # If reset fails, wipe and re-clone
                    shutil.rmtree(target_path, ignore_errors=True)
                    target_path.mkdir(parents=True, exist_ok=True)
        else:
            # Directory exists but no .git — wipe it so clone has a clean target.
            shutil.rmtree(target_path, ignore_errors=True)
            target_path.mkdir(parents=True, exist_ok=True)
    else:
        target_path.mkdir(parents=True, exist_ok=True)

    # ------------------------------------------------------------------
    # Clone if we still don't have a .git directory.
    # ------------------------------------------------------------------
    repo = None
    if not (target_path / ".git").exists():
        try:
            _git_logger.info(
                "[git] CLONE_STARTED url=%s branch=%s target=%s",
                _safe_url(clone_url), branch or "default", target_path,
            )
            # NOTE: --filter=blob:none (partial clone) is intentionally NOT used here.
            # On large repos GitHub CDN returns HTTP 408 on the blob pack fetch, which
            # creates .git but leaves the working tree empty — a silent failure that
            # causes 0 files to be scanned downstream. --depth=1 --single-branch gives
            # reliable shallow clones without the partial-clone CDN timeout risk.
            
            max_attempts = 3
            clone_timeout_s = int(os.getenv("REPOBRAIN_CLONE_TIMEOUT_S", "180"))
            last_err = None
            for attempt in range(1, max_attempts + 1):
                try:
                    if branch:
                        try:
                            repo = Repo.clone_from(
                                clone_url, target_path, branch=branch,
                                env=env, multi_options=["--template=", "--depth=1", "--single-branch"],
                                kill_after_timeout=clone_timeout_s,
                            )
                        except GitCommandError as e:
                            branch_err = str(e).lower()
                            if "repository not found" in branch_err or "no such repository" in branch_err:
                                raise ValueError(_classify_clone_error(e, repo_url)) from e
                            if "not found" in branch_err or "did not match" in branch_err or "invalid" in branch_err:
                                raise ValueError(
                                    f"Requested branch or tag '{branch}' was not found in {_safe_url(repo_url)}."
                                ) from e
                            else:
                                raise ValueError(_classify_clone_error(e, repo_url)) from e
                    else:
                        try:
                            repo = Repo.clone_from(
                                clone_url, target_path,
                                env=env, multi_options=["--template=", "--depth=1", "--single-branch"],
                                kill_after_timeout=clone_timeout_s,
                            )
                        except GitCommandError as e:
                            raise ValueError(_classify_clone_error(e, repo_url)) from e
                    # Success
                    break
                except ValueError as e:
                    last_err = e
                    if attempt < max_attempts and "shallow.lock" in str(e).lower():
                        _git_logger.warning("[git] Caught shallow.lock filesystem race (attempt %d/%d). Retrying...", attempt, max_attempts)
                        shutil.rmtree(target_path, ignore_errors=True)
                        target_path.mkdir(parents=True, exist_ok=True)
                        import time
                        time.sleep(2)
                    else:
                        raise
            
            if repo is None and last_err:
                raise last_err

            # Verify the working tree was actually populated (guards against
            # silent checkout failures from CDN timeouts or partial clones).
            _verify_working_tree(target_path)
            _check_cloned_repo_size(target_path)
            _git_logger.info(
                "[git] CLONE_COMPLETED url=%s target=%s",
                _safe_url(clone_url), target_path,
            )

        except ValueError:
            # Clean up partial clone so next retry starts fresh.
            _git_logger.error(
                "[git] CLONE_FAILED url=%s target=%s — cleaning up",
                _safe_url(clone_url), target_path,
            )
            shutil.rmtree(target_path, ignore_errors=True)
            raise

    else:
        # .git already present — open and try a fetch (best-effort).
        repo = Repo(target_path)
        try:
            repo.remotes.origin.fetch(env=env)
        except GitCommandError:
            pass  # Ignore fetch errors when we already have local data.

    # ------------------------------------------------------------------
    # Checkout the requested branch and ensure working tree is clean.
    # ------------------------------------------------------------------
    if repo is not None:
        try:
            if branch:
                repo.git.checkout(branch)
            repo.git.reset("--hard")
        except GitCommandError:
            pass  # Stick with whatever branch was cloned/reset.

    # ------------------------------------------------------------------
    # Resolve HEAD commit.
    # ------------------------------------------------------------------
    try:
        commit_sha = repo.head.commit.hexsha
    except Exception:
        commit_sha = "unknown"

    return target_path, commit_sha
