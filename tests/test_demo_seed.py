from phishscale.db import session_factory
from phishscale.demo_seed import demo_records, seed_demo
from phishscale.models import Corpus, Detector, Organization


def test_demo_records_are_inert_and_balanced():
    records = demo_records()
    phish = [r for r in records if r["label"] == "phish"]
    assert len(phish) == 144 and len(records) - len(phish) == 96
    assert all("[LINK]" in r["body_text"] and "http" not in r["body_text"] for r in phish)


def test_seed_demo_is_idempotent(app_env, tmp_path):
    keys = tmp_path / "keys.json"
    with session_factory()() as session:
        first = seed_demo(session, "http://127.0.0.1:8002/classify", keys)
        session.commit()
    with session_factory()() as session:
        second = seed_demo(session, "http://127.0.0.1:8002/classify", keys)
        session.commit()
        assert session.query(Organization).count() == 2
        assert session.query(Corpus).one().status == "frozen"
        assert session.query(Detector).count() == 1
    assert first["imported"] == 240 and second["imported"] == 0
    assert first["keys_written_to"] == str(keys) and second["keys_written_to"] is None
    assert oct(keys.stat().st_mode)[-3:] == "600"
