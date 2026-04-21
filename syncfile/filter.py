import fnmatch
import os
from dataclasses import dataclass, field
from enum import Enum


class FilterMode(str, Enum):
    BLACKLIST = "blacklist"
    WHITELIST = "whitelist"


@dataclass
class FilterRule:
    mode: FilterMode = FilterMode.BLACKLIST
    patterns: list = field(default_factory=list)

    @staticmethod
    def _norm(p: str) -> str:
        return p.replace("\\", "/").strip()

    def _match_one(self, pattern: str, relpath: str) -> bool:
        p = self._norm(pattern)
        rel = self._norm(relpath)
        if not p:
            return False

        # Directory pattern (ends with /) - match dir itself or anything inside
        if p.endswith("/"):
            base = p.rstrip("/")
            if rel == base or rel.startswith(base + "/"):
                return True
            # Also allow glob in dir pattern: e.g. build*/
            parts = rel.split("/")
            for i in range(len(parts)):
                prefix = "/".join(parts[: i + 1])
                if fnmatch.fnmatch(prefix, base):
                    return True
            return False

        # Full-path glob match
        if fnmatch.fnmatch(rel, p):
            return True
        # Basename match (e.g. "*.log" should match files anywhere)
        if "/" not in p and fnmatch.fnmatch(os.path.basename(rel), p):
            return True
        # Match any path component (e.g. "node_modules" matches any segment)
        if "/" not in p:
            for part in rel.split("/"):
                if fnmatch.fnmatch(part, p):
                    return True
        return False

    def matches_any(self, relpath: str) -> bool:
        for pat in self.patterns:
            if self._match_one(pat, relpath):
                return True
        return False

    def should_include_file(self, relpath: str) -> bool:
        """True if this file should be transferred/managed."""
        matched = self.matches_any(relpath)
        if self.mode == FilterMode.BLACKLIST:
            return not matched
        return matched

    def should_traverse_dir(self, relpath: str) -> bool:
        """True if we should walk into this directory."""
        if self.mode == FilterMode.BLACKLIST:
            # Skip directories matching blacklist (e.g. node_modules/)
            return not self.matches_any(relpath)
        # Whitelist: always traverse; filtering happens at file level
        return True
