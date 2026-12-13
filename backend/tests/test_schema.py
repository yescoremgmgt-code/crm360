"""The ORM models must describe the same tables and columns the migrations create."""
from alembic.autogenerate import compare_metadata
from alembic.migration import MigrationContext

from app.models import Base

STRUCTURAL = {"add_table", "remove_table", "add_column", "remove_column"}


def _flatten(diffs):
    for d in diffs:
        if isinstance(d, list):
            yield from _flatten(d)
        else:
            yield d


def test_models_match_migrated_schema(migrated_database):
    with migrated_database.connect() as conn:
        ctx = MigrationContext.configure(conn, opts={"compare_type": False})
        diffs = list(_flatten(compare_metadata(ctx, Base.metadata)))

    structural = [
        d for d in diffs
        if isinstance(d, tuple) and d[0] in STRUCTURAL
        and not (d[0] == "remove_table" and d[1].name == "alembic_version")
    ]
    nullability = [
        d for d in diffs
        if isinstance(d, tuple) and d[0] == "modify_nullable"
    ]
    assert structural == [], structural
    assert nullability == [], nullability


def test_task_codes_are_generated(db, admin):
    from app.models import Task

    t1 = Task(title="Launch Meta Ads Campaign", created_by_id=admin.id)
    t2 = Task(title="Second", created_by_id=admin.id)
    db.add_all([t1, t2])
    db.commit()
    db.refresh(t1)
    db.refresh(t2)
    assert (t1.task_code, t2.task_code) == ("TASK-0001", "TASK-0002")
