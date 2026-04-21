import json
from dataclasses import dataclass, field, asdict
from pathlib import Path


PROFILES_DIR = Path.home() / ".syncfile" / "profiles"


@dataclass
class SyncProfile:
    name: str = "default"
    local_path: str = ""
    remote_host: str = ""
    remote_port: int = 22
    remote_user: str = ""
    remote_password: str = ""
    remote_key_path: str = ""
    remote_path: str = ""
    filter_mode: str = "blacklist"
    patterns: list = field(default_factory=list)
    sync_interval: int = 5
    delete_extra_remote: bool = True
    save_password: bool = False

    def to_dict(self) -> dict:
        d = asdict(self)
        if not d.get("save_password"):
            d["remote_password"] = ""
        return d

    @classmethod
    def from_dict(cls, d: dict) -> "SyncProfile":
        valid = {f.name for f in cls.__dataclass_fields__.values()}
        return cls(**{k: v for k, v in d.items() if k in valid})


def _profile_path(name: str) -> Path:
    safe = "".join(c for c in name if c.isalnum() or c in "-_ ").strip() or "default"
    return PROFILES_DIR / f"{safe}.json"


def list_profiles() -> list:
    PROFILES_DIR.mkdir(parents=True, exist_ok=True)
    return sorted(p.stem for p in PROFILES_DIR.glob("*.json"))


def load_profile(name: str) -> SyncProfile:
    path = _profile_path(name)
    if not path.exists():
        raise FileNotFoundError(f"Profile '{name}' not found at {path}")
    with open(path, "r", encoding="utf-8") as f:
        return SyncProfile.from_dict(json.load(f))


def save_profile(profile: SyncProfile) -> Path:
    PROFILES_DIR.mkdir(parents=True, exist_ok=True)
    path = _profile_path(profile.name)
    with open(path, "w", encoding="utf-8") as f:
        json.dump(profile.to_dict(), f, indent=2, ensure_ascii=False)
    return path


def delete_profile(name: str) -> None:
    path = _profile_path(name)
    if path.exists():
        path.unlink()
