"""Ayarlar: ortam değişkenlerinden ve proje kökündeki .env dosyasından okunur."""
from __future__ import annotations

import json
import os
from dataclasses import dataclass
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def _load_dotenv() -> None:
    p = ROOT / ".env"
    if not p.exists():
        return
    for line in p.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        k, v = line.split("=", 1)
        os.environ.setdefault(k.strip(), v.strip())


_load_dotenv()


@dataclass(frozen=True)
class Provider:
    """Model sağlayıcısı: Anthropic uyumlu bir adres, bir model adı ve bir anahtar."""

    base_url: str
    token: str
    model: str


def provider() -> Provider:
    base = os.environ.get("ROTA_MODEL_BASE_URL", "")
    token = os.environ.get("ROTA_MODEL_TOKEN", "")
    settings = os.environ.get("ROTA_PROVIDER_SETTINGS", "")
    if settings and (not base or not token):
        env = json.loads(Path(settings).expanduser().read_text(encoding="utf-8")).get("env", {})
        base = base or env.get("ANTHROPIC_BASE_URL", "")
        token = token or env.get("ANTHROPIC_AUTH_TOKEN", "") or env.get("ANTHROPIC_API_KEY", "")
    if not base or not token:
        raise RuntimeError("Model sağlayıcısı ayarlı değil: ROTA_MODEL_BASE_URL ve ROTA_MODEL_TOKEN ya da ROTA_PROVIDER_SETTINGS gerekli.")
    return Provider(base.rstrip("/"), token, os.environ.get("ROTA_MODEL_NAME", "glm-5.4"))


DB_URL = os.environ.get("ROTA_DB", "postgresql://rota:rota-dev@localhost:55432/rota")
# İş kayıtları, belgeler ve kod birbirinden bağımsız üç sağlayıcıdır; her biri ayrı seçilir ve kişinin her biri için ayrı erişim anahtarı olur.
PROVIDERS = {
    "issue": os.environ.get("ROTA_ISSUE_PROVIDER", "gitea"),
    "docs": os.environ.get("ROTA_DOCS_PROVIDER", "gitea"),
    "code": os.environ.get("ROTA_CODE_PROVIDER", "gitea"),
}
JIRA_URL = os.environ.get("ROTA_JIRA_URL", "http://localhost:8181").rstrip("/")
CONFLUENCE_URL = os.environ.get("ROTA_CONFLUENCE_URL", "http://localhost:8190").rstrip("/")
BITBUCKET_URL = os.environ.get("ROTA_BITBUCKET_URL", "http://localhost:7990").rstrip("/")
BITBUCKET_INTERNAL_URL = os.environ.get("ROTA_BITBUCKET_INTERNAL_URL", "").rstrip("/") or BITBUCKET_URL  # ajan konteynerinin araca eriştiği adres
PUBLIC_URL = os.environ.get("ROTA_PUBLIC_URL", "http://localhost:4180").rstrip("/")
GITLAB_URL = os.environ.get("ROTA_GITLAB_URL", "http://localhost:8929").rstrip("/")
GITLAB_INTERNAL_URL = os.environ.get("ROTA_GITLAB_INTERNAL_URL", "").rstrip("/") or GITLAB_URL  # ajan konteynerinin araca eriştiği adres
GITEA_URL = os.environ.get("ROTA_GITEA_URL", "http://localhost:3300").rstrip("/")
GITEA_INTERNAL_URL = os.environ.get("ROTA_GITEA_INTERNAL_URL", "http://gitea:3000").rstrip("/")
RUNNER_IMAGE = os.environ.get("ROTA_RUNNER_IMAGE", "rota-runner:dev")
RUNNER_NETWORK = os.environ.get("ROTA_RUNNER_NETWORK", "rota")
DEV_DIR = ROOT / ".dev"
AGENT_USER = "rota-ajan"
TRACKER_REPO = "talepler"

# Süreler iş günü cinsindendir ve varsayılan değerlerdir.
TAKEOVER_IDLE_DAYS = 1
MAX_AGENT_TRIES = 3
MAX_UAT_ROUNDS = 3

TEST = False  # testler True yapar: araç okumaları önbelleğe alınmaz
