import os
from dataclasses import dataclass
from pathlib import Path
from dotenv import load_dotenv

load_dotenv()

PROJECT_ROOT = Path(__file__).resolve().parents[2]

@dataclass(frozen=True)
class Settings:
    app_name: str = "Target Analyzer"
    app_version: str = "0.1.0"
    api_prefix: str = "/api/v1"

    database_url: str = os.getenv(
        "DATABASE_URL",
        "postgresql+psycopg://target:change_this_password@localhost:5432/target",
    )

    jwt_secret_key: str = os.getenv(
        "JWT_SECRET_KEY",
        "",
    )

    jwt_algorithm: str = "HS256"

    jwt_access_token_expire_minutes: int = 60

    media_root: Path = Path(
        os.getenv(
            "MEDIA_ROOT",
            str(PROJECT_ROOT / "data" / "media"),
        )
    )


settings = Settings()