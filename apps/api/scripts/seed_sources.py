from sqlalchemy import create_engine
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from apps.api.app.config import get_settings
from apps.api.app.db.models import Source


def seed_sources(session: Session) -> None:
    session.execute(
        insert(Source)
        .values(name="Devpost", base_url="https://devpost.com", scraper_status="pending")
        .on_conflict_do_nothing()
    )
    session.commit()


def main() -> None:
    engine = create_engine(get_settings().database_url)
    with Session(engine) as session:
        seed_sources(session)
    engine.dispose()


if __name__ == "__main__":
    main()
