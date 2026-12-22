from pathlib import Path
import psycopg
from app.config import settings

schema_path = Path(__file__).parent / "app" / "schema.sql"


def main():
    with psycopg.connect(settings.database_url) as conn:
        conn.execute(schema_path.read_text(encoding="utf-8"))
    print("schema applied")


if __name__ == "__main__":
    main()