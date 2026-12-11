import logging
import os
import time
from pathlib import Path
from typing import Dict, List, Optional, Tuple, Any

from dulwich.objects import Blob, Tree, Commit
from dulwich.repo import Repo

from fle.env import FactorioInstance
from fle.commons.models.game_state import GameState

logger = logging.getLogger(__name__)


class FactorioMCPRepository:
    """
    Version control system for Factorio game states and project files using Dulwich.

    Uses .claude-code as the working directory:
    - If current directory is named .claude-code, uses it directly
    - If .claude-code exists as subdirectory, uses that
    - Otherwise creates .claude-code as a new subdirectory
    """

    def __init__(self, instance: FactorioInstance):
        # Determine the appropriate working directory
        current_dir = os.getcwd()
        current_dirname = os.path.basename(current_dir)

        # Check if we're already in a .claude-code directory
        if current_dirname == ".claude-code":
            # We're already in .claude-code, use current directory as repo
            self.repo_dir = current_dir
        else:
            # Check if .claude-code exists in current directory
            claude_code_path = os.path.join(current_dir, ".claude-code")
            if os.path.exists(claude_code_path) and os.path.isdir(claude_code_path):
                # .claude-code exists as subdirectory, use it
                self.repo_dir = os.path.abspath(claude_code_path)
            else:
                # Create .claude-code as subdirectory
                self.repo_dir = os.path.abspath(claude_code_path)
                os.makedirs(self.repo_dir, exist_ok=True)

        # Create instance-specific repo directory
        instance_id = instance.tcp_port
        self.instance_repo_dir = os.path.join(self.repo_dir, f"instance_{instance_id}")
        os.makedirs(self.instance_repo_dir, exist_ok=True)

        # Initialize repository (either from disk or create new)
        if os.path.exists(os.path.join(self.instance_repo_dir, ".git")):
            self.repo = Repo(self.instance_repo_dir)
        else:
            # Initialize a new repo
            self.repo = Repo.init(self.instance_repo_dir)

        self.branch = b"refs/heads/main"
        self.current_branch = "main"
        self.instance = instance
        self.branches = {"main": None}
        self.tags = {}  # Named commits for quick reference
        self.undo_stack = []  # Stack of commit IDs for undo operations

        # Initialize repo if needed
        if not self._has_commits():
            self._init_repo()
        else:
            # Load existing state
            self._load_existing_state()

    def _has_commits(self):
        """Check if the repository has any commits"""
        try:
            refs_dict = self.repo.refs.as_dict()
            return self.branch in refs_dict
        except Exception as e:
            print(f"Error checking for commits: {str(e)}")
            return False

    def _load_existing_state(self):
        """Load existing state from disk repository"""
        try:
            # Load branches using proper refs iteration
            refs_dict = self.repo.refs.as_dict()
            for ref_name, ref_value in refs_dict.items():
                if ref_name.startswith(b"refs/heads/"):
                    branch_name = ref_name.decode("utf-8").replace("refs/heads/", "")
                    self.branches[branch_name] = ref_value.decode("utf-8")
                elif ref_name.startswith(b"refs/tags/"):
                    tag_name = ref_name.decode("utf-8").replace("refs/tags/", "")
                    self.tags[tag_name] = ref_value.decode("utf-8")

            # Initialize undo stack with commit history
            if self.branch in refs_dict:
                history = self.get_history(max_count=100)
                self.undo_stack = [commit["id"] for commit in reversed(history)]
        except Exception as e:
            print(f"Error loading existing repository state: {str(e)}")
            # Provide fallback to prevent startup failure
            if not self.branches:
                self.branches = {"main": None}

    def _init_repo(self):
        """Initialize the repository with an empty commit"""
        self.repo.refs.set_symbolic_ref(b"HEAD", self.branch)
        initial_state = GameState.from_instance(self.instance)
        self.commit(initial_state, "Initial state", None)

    def _make_blob(self, data: str) -> Tuple[bytes, Blob]:
        """Create a blob object from string data"""
        blob = Blob.from_string(data.encode("utf-8"))
        self.repo.object_store.add_object(blob)
        return blob.id, blob

    def _make_blob_from_bytes(self, data: bytes) -> Tuple[bytes, Blob]:
        """Create a blob object from bytes data"""
        blob = Blob.from_string(data)
        self.repo.object_store.add_object(blob)
        return blob.id, blob

    def _make_tree(self, entries: Dict[str, Tuple[int, bytes]]) -> Tuple[bytes, Tree]:
        """Create a tree object from a dictionary of entries"""
        tree = Tree()
        for name, (mode, blob_id) in entries.items():
            tree.add(name.encode("utf-8"), mode, blob_id)
        self.repo.object_store.add_object(tree)
        return tree.id, tree

    def _scan_working_directory(self) -> Dict[str, bytes]:
        """
        Scan the instance repo directory for files to include in commits.
        Returns a dict of relative_path -> file_content_bytes
        """
        files_to_track = {}

        # Define patterns to ignore
        ignore_patterns = [
            ".git",
            "__pycache__",
            "*.pyc",
            ".DS_Store",
            "*.swp",
            "*.swo",
            ".factorio_mcp_repo",  # Don't track nested repos
        ]

        # Walk through the instance repo directory
        for root, dirs, files in os.walk(self.instance_repo_dir):
            # Filter out ignored directories
            dirs[:] = [d for d in dirs if d not in ignore_patterns]

            for file_name in files:
                # Skip ignored files
                if any(
                    file_name.endswith(pattern.replace("*", ""))
                    for pattern in ignore_patterns
                    if "*" in pattern
                ):
                    continue
                if file_name in ignore_patterns:
                    continue

                file_path = os.path.join(root, file_name)

                # Get relative path from instance repo dir
                rel_path = os.path.relpath(file_path, self.instance_repo_dir)

                # Skip if it's a git internal file
                if ".git" in rel_path:
                    continue

                # Read file content
                try:
                    with open(file_path, "rb") as f:
                        files_to_track[rel_path] = f.read()
                except Exception as e:
                    print(f"Warning: Could not read file {rel_path}: {str(e)}")

        return files_to_track

    def commit(
        self,
        state: GameState,
        message: str,
        policy: Optional[str] = None,
        include_files: bool = True,
    ) -> str:
        """
        Create a commit with the given state, message, and optionally tracked files

        Args:
            state: Game state to commit
            message: Commit message
            policy: Optional Python code that was executed
            include_files: Whether to include working directory files in the commit
        """
        # Create blobs for state and policy
        state_id, state_blob = self._make_blob(state.to_raw())

        # Create tree entries
        entries = {"gamestate.json": (0o100644, state_id)}

        if policy:
            policy_id, policy_blob = self._make_blob(policy)
            entries["policy.py"] = (0o100644, policy_id)

        # Add working directory files if requested
        if include_files:
            tracked_files = self._scan_working_directory()
            for file_path, file_content in tracked_files.items():
                # Skip gamestate.json and policy.py as they're already handled
                if file_path in ["gamestate.json", "policy.py"]:
                    continue

                file_id, file_blob = self._make_blob_from_bytes(file_content)
                # Use forward slashes for consistency in git tree
                git_path = file_path.replace("\\", "/")
                entries[git_path] = (0o100644, file_id)

        # Create tree
        tree_id, tree = self._make_tree(entries)

        # Create commit
        commit = Commit()
        commit.tree = tree_id
        commit.author = commit.committer = b"FLE-Agent <agent@fle.local>"
        commit.commit_time = commit.author_time = int(time.time())
        commit.commit_timezone = commit.author_timezone = 0
        commit.message = message.encode("utf-8")

        parent = self.repo.refs.as_dict().get(self.branch)
        if parent is not None:
            commit.parents = [parent]

        # Add the commit object to the object store
        self.repo.object_store.add_object(commit)

        if parent is None:
            updated = self.repo.refs.add_if_new(self.branch, commit.id)
        else:
            updated = self.repo.refs.set_if_equals(self.branch, parent, commit.id)
        if not updated:
            raise RuntimeError("The checkpoint branch changed during commit")

        # Update our internal tracking to match refs state
        commit_id = commit.id.decode("utf-8")
        self.branches[self.current_branch] = commit_id

        # Add to undo stack
        self.undo_stack.append(commit_id)

        # Make sure refs are stored to disk
        try:
            self.repo.refs.pack_refs()
        except Exception as e:
            print(f"Warning: Could not pack refs: {str(e)}")

        return commit_id

    def restore_files_from_commit(self, commit_id: str | bytes) -> Dict[str, str]:
        """
        Restore files from a specific commit to the working directory.
        Returns a dict of files that were restored.
        """
        commit_id = (
            commit_id.encode("utf-8") if isinstance(commit_id, str) else commit_id
        )
        restored_files = {}
        commit = self.repo.object_store[commit_id]
        tree = self.repo.object_store[commit.tree]
        working_dir = Path(self.instance_repo_dir).resolve()
        for name, _, blob_id in tree.items():
            name = name.decode("utf-8")

            if name == "gamestate.json":
                continue
            file_path = (working_dir / name).resolve()
            relative_path = file_path.relative_to(working_dir)
            if relative_path.parts and relative_path.parts[0].lower() == ".git":
                raise ValueError("A checkpoint cannot write to its Git metadata")
            blob = self.repo.object_store[blob_id]
            file_path.parent.mkdir(parents=True, exist_ok=True)
            file_path.write_bytes(blob.data)
            restored_files[name] = f"Restored ({len(blob.data)} bytes)"

        return restored_files

    def tag_commit(self, name: str, commit_id: Optional[str] = None) -> str:
        """Create a named tag for a commit (default: current HEAD)"""
        if commit_id is None:
            try:
                refs_dict = self.repo.refs.as_dict()
                if self.branch in refs_dict:
                    commit_id = refs_dict[self.branch].decode("utf-8")
                else:
                    raise ValueError("No current HEAD to tag")
            except Exception as e:
                raise ValueError(f"Error getting current HEAD: {str(e)}")

        # Update internal tags dictionary for our tracking
        self.tags[name] = commit_id

        # Create a Git tag reference properly
        tag_ref = f"refs/tags/{name}".encode("utf-8")
        commit_id_bytes = commit_id.encode("utf-8")

        # Use atomic operation to set the tag
        self.repo.refs.add_if_new(tag_ref, commit_id_bytes)

        # Ensure refs are persisted to disk
        try:
            self.repo.refs.pack_refs()
        except Exception as e:
            print(f"Warning: Could not pack refs for tag: {str(e)}")

        return commit_id

    def get_tag(self, name: str) -> Optional[str]:
        """Get commit ID for a named tag"""
        return self.tags.get(name)

    def list_tags(self) -> Dict[str, str]:
        """List all tags and their commit IDs"""
        return self.tags

    def checkout(self, ref: str, *, restore_game: bool = False) -> str:
        """Restore a checkpoint and make it the current version."""
        branch = self.branch
        if ref in self.branches and ref not in self.tags:
            branch = f"refs/heads/{ref}".encode("utf-8")
            commit_id = self.repo.refs[branch]
        else:
            commit_id = self.tags.get(ref, ref).encode("utf-8")
        previous_head = self.repo.refs[branch]

        if restore_game:
            if not self.apply_to_instance(commit_id):
                raise RuntimeError(f"Failed to restore checkpoint {ref}")
        else:
            self.restore_files_from_commit(commit_id)

        if not self.repo.refs.set_if_equals(branch, previous_head, commit_id):
            raise RuntimeError("The checkpoint branch changed during restoration")
        self.repo.refs.set_symbolic_ref(b"HEAD", branch)
        self.branch = branch
        self.current_branch = branch.decode("utf-8").removeprefix("refs/heads/")
        self._load_existing_state()
        return commit_id.decode("utf-8")

    def apply_to_instance(self, commit_id: str | bytes | None = None) -> bool:
        """Apply a specific commit to the game instance and restore files"""
        try:
            if commit_id is None:
                commit_id = self.repo.refs[self.branch]
            elif isinstance(commit_id, str):
                commit_id = commit_id.encode("utf-8")
            commit = self.repo.object_store[commit_id]
            tree = self.repo.object_store[commit.tree]
            if b"gamestate.json" in tree:
                state_id = tree[b"gamestate.json"][1]
                state_blob = self.repo.object_store[state_id]
                state = GameState.parse_raw(state_blob.data.decode("utf-8"))
                self.instance.reset(game_state=state)
                self.restore_files_from_commit(commit_id)
                return True
        except Exception:
            logger.exception("Error applying checkpoint %s", commit_id)

        return False

    def undo(self) -> Optional[str]:
        """
        Undo to the previous commit.
        Returns the commit ID that was restored, or None if no more history.
        """
        if len(self.undo_stack) <= 1:
            return None
        if self.repo.refs[self.branch] != self.undo_stack[-1].encode("utf-8"):
            raise RuntimeError("The checkpoint branch changed before undo")
        return self.checkout(self.undo_stack[-2], restore_game=True)

    def get_policy(self, commit_id: str) -> Optional[str]:
        """Get the policy associated with a commit"""
        commit_id = (
            commit_id.encode("utf-8") if isinstance(commit_id, str) else commit_id
        )

        try:
            try:
                commit = self.repo.object_store[commit_id]
            except KeyError:
                # Try to load from disk if needed
                self.repo.do_pack()
                commit = self.repo.object_store[commit_id]

            try:
                tree = self.repo.object_store[commit.tree]
            except KeyError:
                # Try to load tree from disk
                self.repo.do_pack()
                tree = self.repo.object_store[commit.tree]

            if b"policy.py" in tree:
                policy_id = tree[b"policy.py"][1]
                try:
                    policy_blob = self.repo.object_store[policy_id]
                except KeyError:
                    # Try to load blob from disk
                    self.repo.do_pack()
                    policy_blob = self.repo.object_store[policy_id]

                return policy_blob.data.decode("utf-8")
        except KeyError:
            pass
        except Exception as e:
            print(f"Error getting policy: {str(e)}")

        return None

    def get_file_from_commit(self, commit_id: str, file_path: str) -> Optional[str]:
        """Get a specific file from a commit"""
        commit_id = (
            commit_id.encode("utf-8") if isinstance(commit_id, str) else commit_id
        )
        file_path = file_path.replace("\\", "/")  # Normalize path

        try:
            commit = self.repo.object_store[commit_id]
            tree = self.repo.object_store[commit.tree]

            file_path_bytes = file_path.encode("utf-8")
            if file_path_bytes in tree:
                mode, blob_id = tree[file_path_bytes]
                blob = self.repo.object_store[blob_id]
                return blob.data.decode("utf-8")
        except Exception as e:
            print(f"Error getting file {file_path} from commit: {str(e)}")

        return None

    def list_files_in_commit(self, commit_id: str) -> List[str]:
        """List all files tracked in a specific commit"""
        commit_id = (
            commit_id.encode("utf-8") if isinstance(commit_id, str) else commit_id
        )
        files = []

        try:
            commit = self.repo.object_store[commit_id]
            tree = self.repo.object_store[commit.tree]

            for name, _, _ in tree.items():
                files.append(name.decode("utf-8"))
        except Exception as e:
            print(f"Error listing files in commit: {str(e)}")

        return files

    def get_history(self, max_count=10) -> List[Dict[str, Any]]:
        """Get commit history"""
        history = []
        try:
            if self.branch not in self.repo.refs:
                return history

            commit_id = self.repo.refs[self.branch]

            while commit_id and len(history) < max_count:
                try:
                    try:
                        commit = self.repo.object_store[commit_id]
                    except KeyError:
                        # Try to load from disk if needed
                        self.repo.do_pack()
                        commit = self.repo.object_store[commit_id]

                    # Get list of files in this commit
                    tree = self.repo.object_store[commit.tree]
                    file_count = len(list(tree.items()))

                    history.append(
                        {
                            "id": commit_id.decode("utf-8")
                            if isinstance(commit_id, bytes)
                            else commit_id,
                            "message": commit.message.decode("utf-8"),
                            "timestamp": commit.commit_time,
                            "has_policy": self._has_policy(commit.tree),
                            "file_count": file_count,
                        }
                    )

                    if commit.parents:
                        commit_id = commit.parents[0]
                    else:
                        break
                except KeyError:
                    # Can't find the commit, maybe it's not loaded
                    break
                except Exception as e:
                    print(f"Error processing commit {commit_id}: {str(e)}")
                    break
        except Exception as e:
            print(f"Error getting history: {str(e)}")

        return history

    def _has_policy(self, tree_id):
        """Check if a tree contains a policy file"""
        try:
            try:
                tree = self.repo.object_store[tree_id]
            except KeyError:
                # Try to load from disk if needed
                self.repo.do_pack()
                tree = self.repo.object_store[tree_id]

            return b"policy.py" in tree
        except Exception:
            return False

    def diff_policies(self, commit_id1: str, commit_id2: str) -> Dict[str, Any]:
        """
        Compare policies between two commits.
        Returns information about the differences.
        """
        try:
            policy1 = self.get_policy(commit_id1)
            policy2 = self.get_policy(commit_id2)

            if policy1 is None and policy2 is None:
                return {
                    "status": "no_policies",
                    "message": "Neither commit has a policy",
                }

            if policy1 is None:
                return {
                    "status": "added",
                    "message": "Policy added in second commit",
                    "policy": policy2,
                }

            if policy2 is None:
                return {
                    "status": "removed",
                    "message": "Policy removed in second commit",
                    "policy": policy1,
                }

            # Both commits have policies, compute line-based diff
            import difflib

            diff = list(
                difflib.unified_diff(
                    policy1.splitlines(keepends=True),
                    policy2.splitlines(keepends=True),
                    fromfile=f"policy-{commit_id1[:8]}.py",
                    tofile=f"policy-{commit_id2[:8]}.py",
                )
            )

            return {
                "status": "modified",
                "message": "Policy modified between commits",
                "diff": "".join(diff),
                "policy1": policy1,
                "policy2": policy2,
            }
        except Exception as e:
            return {"status": "error", "message": f"Error comparing policies: {str(e)}"}
