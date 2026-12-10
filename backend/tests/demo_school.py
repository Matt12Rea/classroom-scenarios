"""Shared set-up for the end-to-end test modules (test_api.py, test_security.py).

Both modules talk to the same test database. Each one changes it (sessions get flagged
and paused, sign-ins fail, scenarios are created and deleted), so each rebuilds the demo
school from scratch before it runs. That way every module starts from the state described
in docs/DEMO_GUIDE.md, whatever ran before it and in whatever order.

Imports are inside the function so that test_logic.py and test_exports.py, which need no
web framework or database, never load this.
"""


def rebuild():
    import seed
    from app import security, settings_store
    from app.database import Base, SessionLocal, engine, init_db

    Base.metadata.drop_all(engine)
    init_db()
    settings_store.invalidate()        # forget any AI settings cached from the old database
    security.reset_rate_limits()       # in-memory and stored rate-limit counters
    db = SessionLocal()
    try:
        seed.demo(db)
    finally:
        db.close()
