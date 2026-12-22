"""Shared pytest fixtures for Twiggy Genie V1.

Uses TEST_DATABASE_URL (PostgreSQL only). Never mutates production databases.
"""

from collections.abc import Generator
from decimal import Decimal

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, text
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session, sessionmaker
from sqlalchemy.pool import NullPool

from app.core.config import get_settings
from app.core.database import get_db
from app.main import app
from app.models import Base, Dish, Restaurant, VegType


def _create_test_engine():
    settings = get_settings()
    if not settings.test_database_url:
        pytest.skip("TEST_DATABASE_URL is not configured.")
    if settings.test_database_url == settings.database_url:
        pytest.fail(
            "TEST_DATABASE_URL must point to a separate Neon branch/database, not DATABASE_URL."
        )
    engine = create_engine(
        settings.test_database_url,
        poolclass=NullPool,
        pool_pre_ping=True,
        future=True,
    )
    try:
        with engine.connect() as conn:
            conn.execute(text("SELECT 1"))
    except SQLAlchemyError as exc:
        engine.dispose()
        pytest.skip(f"PostgreSQL test database unavailable at TEST_DATABASE_URL: {exc}")
    return engine


@pytest.fixture(scope="session")
def test_engine():
    engine = _create_test_engine()
    Base.metadata.drop_all(bind=engine)
    Base.metadata.create_all(bind=engine)
    yield engine
    Base.metadata.drop_all(bind=engine)
    engine.dispose()


@pytest.fixture()
def db_session(test_engine) -> Generator[Session, None, None]:
    TestingSessionLocal = sessionmaker(
        bind=test_engine, autoflush=False, autocommit=False, expire_on_commit=False
    )
    with TestingSessionLocal() as session:
        # Clean all tables between tests for strict isolation
        for table in reversed(Base.metadata.sorted_tables):
            session.execute(text(f'TRUNCATE TABLE "{table.name}" CASCADE'))
        session.commit()
        yield session


@pytest.fixture(scope="session")
def _session_client(test_engine) -> Generator[TestClient, None, None]:
    with TestClient(app) as test_client:
        yield test_client


@pytest.fixture()
def client(_session_client: TestClient, db_session: Session) -> Generator[TestClient, None, None]:
    def override_get_db() -> Generator[Session, None, None]:
        yield db_session

    app.dependency_overrides[get_db] = override_get_db
    yield _session_client
    app.dependency_overrides.clear()


@pytest.fixture()
def seeded_catalog(db_session: Session) -> dict[str, object]:
    """Minimal catalog fixtures covering open/closed, diets, allergens, and unknown data."""
    r_open = Restaurant(
        id="R001",
        name="Chaat Hub 1",
        description="South Indian favourites in Bengaluru, cooked fresh.",
        city="Bengaluru",
        cuisine="South Indian",
        rating=4.7,
        lat=13.04221,
        lng=77.61355,
        open_hours="10:00-23:00",
        opens_at="10:00",
        closes_at="23:00",
        is_open=True,
        price_band=2,
    )
    r_other = Restaurant(
        id="R002",
        name="Biryani Corner 2",
        description="Biryani favourites in Chennai, cooked fresh.",
        city="Chennai",
        cuisine="Biryani",
        rating=4.1,
        lat=13.08,
        lng=80.27,
        open_hours="11:00-23:00",
        opens_at="11:00",
        closes_at="23:00",
        is_open=True,
        price_band=3,
    )
    r_closed = Restaurant(
        id="R013",
        name="Spice Junction 13",
        description="Closed restaurant fixture.",
        city="Bengaluru",
        cuisine="Street Food",
        rating=3.8,
        lat=12.97,
        lng=77.59,
        open_hours="10:00-23:00",
        opens_at="10:00",
        closes_at="23:00",
        is_open=False,
        price_band=1,
    )
    db_session.add_all([r_open, r_other, r_closed])
    db_session.flush()

    dishes = [
        Dish(
            id="D0001",
            restaurant_id="R001",
            name="Mysore Masala Dosa",
            price=Decimal("200.00"),
            veg_type=VegType.VEG.value,
            jain_friendly=False,
            allergens=[],
            spice_level=4,
            prep_minutes=10,
            rating=4.5,
            is_available=True,
        ),
        Dish(
            id="D0002",
            restaurant_id="R001",
            name="Jain Plain Dosa",
            price=Decimal("150.00"),
            veg_type=VegType.VEG.value,
            jain_friendly=True,
            allergens=[],
            spice_level=1,
            prep_minutes=12,
            rating=4.2,
            is_available=True,
        ),
        Dish(
            id="D0003",
            restaurant_id="R001",
            name="Peanut Chutney Idli",
            price=Decimal("120.00"),
            veg_type=VegType.VEG.value,
            jain_friendly=False,
            allergens=["peanut"],
            spice_level=2,
            prep_minutes=10,
            rating=4.4,
            is_available=True,
        ),
        Dish(
            id="D0004",
            restaurant_id="R001",
            name="Egg Roast",
            price=Decimal("180.00"),
            veg_type=VegType.EGG.value,
            jain_friendly=False,
            allergens=["egg"],
            spice_level=3,
            prep_minutes=15,
            rating=4.3,
            is_available=True,
        ),
        Dish(
            id="D0005",
            restaurant_id="R001",
            name="Chicken Chettinad",
            price=Decimal("320.00"),
            veg_type=VegType.NONVEG.value,
            jain_friendly=False,
            allergens=[],
            spice_level=5,
            prep_minutes=20,
            rating=4.6,
            is_available=True,
        ),
        Dish(
            id="D0006",
            restaurant_id="R001",
            name="Mystery Chef Special",
            price=Decimal("250.00"),
            veg_type=VegType.VEG.value,
            jain_friendly=None,  # Unknown Jain compatibility
            allergens=None,      # Unknown allergen info
            spice_level=2,
            prep_minutes=15,
            rating=4.0,
            is_available=True,
        ),
        Dish(
            id="D0007",
            restaurant_id="R002",
            name="Veg Biryani",
            price=Decimal("280.00"),
            veg_type=VegType.VEG.value,
            jain_friendly=False,
            allergens=[],
            spice_level=3,
            prep_minutes=22,
            rating=4.1,
            is_available=True,
        ),
        Dish(
            id="D0008",
            restaurant_id="R013",
            name="Closed Pav Bhaji",
            price=Decimal("160.00"),
            veg_type=VegType.VEG.value,
            jain_friendly=False,
            allergens=[],
            spice_level=2,
            prep_minutes=15,
            rating=3.9,
            is_available=True,
        ),
    ]
    db_session.add_all(dishes)
    db_session.commit()
    return {"restaurants": [r_open, r_other, r_closed], "dishes": dishes}
