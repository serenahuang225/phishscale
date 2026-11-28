import json
import logging
import signal
import threading
from pathlib import Path
from typing import Annotated

import typer
from sqlalchemy import select

from phishscale.config import get_settings
from phishscale.corpus.importers import IMPORTERS
from phishscale.corpus.ingest import freeze_corpus, import_records
from phishscale.db import init_db, session_factory
from phishscale.models import ApiKey, Corpus, Organization, OrgKind, Role, Split
from phishscale.security import generate_key, hash_key

app = typer.Typer(no_args_is_help=True, add_completion=False)


@app.command("init-db")
def init_db_command() -> None:
    added = init_db()
    typer.echo(f"database ready: {get_settings().database_url}")
    if added:
        typer.echo("added columns: " + ", ".join(added))


@app.command("verify-manifest")
def verify_manifest(file: Annotated[Path, typer.Argument(exists=True, dir_okay=False, readable=True)]) -> None:
    from phishscale.controls import verify

    valid, message = verify(json.loads(file.read_text(encoding="utf-8")))
    typer.echo(message)
    raise typer.Exit(0 if valid else 1)


@app.command()
def serve(host: str = "127.0.0.1", port: int = 8000, reload: bool = False) -> None:
    import uvicorn

    uvicorn.run("phishscale.api.app:app", host=host, port=port, reload=reload)


@app.command("seed-demo")
def seed_demo_command(
    demo_detector_url: str = "http://127.0.0.1:8002/classify",
    keys_file: Path = Path("data/demo-keys.json"),
) -> None:
    from phishscale.demo_seed import seed_demo

    init_db()
    with session_factory()() as session:
        result = seed_demo(session, demo_detector_url, keys_file)
        session.commit()
    typer.echo(json.dumps(result, indent=2))
    if result["keys_written_to"]:
        typer.echo(f"New demo API keys were saved to {result['keys_written_to']} (readable only by you).")


@app.command("demo-detector")
def demo_detector(host: str = "127.0.0.1", port: int = 8002, threshold: float = 0.5) -> None:
    import uvicorn

    from phishscale.demo_detector import create_demo_app

    uvicorn.run(create_demo_app(threshold), host=host, port=port)


@app.command()
def worker(verbose: bool = False) -> None:
    from phishscale.engine.worker import Worker

    logging.basicConfig(level=logging.DEBUG if verbose else logging.INFO, format="%(asctime)s %(levelname)s %(name)s %(message)s")
    logging.getLogger("httpx").setLevel(logging.DEBUG if verbose else logging.WARNING)
    init_db()
    stop = threading.Event()
    signal.signal(signal.SIGINT, lambda *_: stop.set())
    signal.signal(signal.SIGTERM, lambda *_: stop.set())
    Worker(session_factory()).run_forever(stop)


@app.command("create-org")
def create_org(name: str, kind: OrgKind = OrgKind.internal) -> None:
    init_db()
    with session_factory()() as session:
        org = session.scalar(select(Organization).where(Organization.name == name))
        if org is None:
            org = Organization(name=name, kind=kind.value)
            session.add(org)
            session.commit()
        typer.echo(json.dumps({"id": org.id, "name": org.name, "kind": org.kind}))


@app.command("create-key")
def create_key(org_id: str, role: Role = Role.viewer, label: str | None = None) -> None:
    init_db()
    with session_factory()() as session:
        if session.get(Organization, org_id) is None:
            raise typer.BadParameter(f"organization {org_id} not found")
        key = generate_key()
        session.add(ApiKey(org_id=org_id, key_hash=hash_key(key), prefix=key[:10], role=role.value, label=label))
        session.commit()
    typer.echo(key)


@app.command("import-corpus")
def import_corpus(
    name: Annotated[str, typer.Option()],
    version: Annotated[str, typer.Option()],
    file: Annotated[Path, typer.Option(exists=True, dir_okay=False, readable=True)],
    format: Annotated[str, typer.Option(help=f"one of {sorted(IMPORTERS)}")] = "jsonl",
    default_split: Split = Split.test,
    description: str | None = None,
    freeze: bool = False,
) -> None:
    importer = IMPORTERS.get(format)
    if importer is None:
        raise typer.BadParameter(f"unknown format {format}; choose one of {sorted(IMPORTERS)}")
    init_db()
    with session_factory()() as session:
        corpus = session.scalar(select(Corpus).where(Corpus.name == name, Corpus.version == version))
        if corpus is None:
            corpus = Corpus(name=name, version=version, description=description)
            session.add(corpus)
            session.flush()
        result = import_records(session, corpus, importer(file), default_split=default_split, placeholder=get_settings().link_placeholder)
        if freeze:
            freeze_corpus(session, corpus)
        session.commit()
        typer.echo(
            json.dumps(
                {
                    "corpus_id": corpus.id,
                    "status": corpus.status,
                    "content_hash": corpus.content_hash,
                    "imported": result.imported,
                    "duplicates": result.duplicates,
                    "rejected": len(result.rejected),
                    "first_rejections": result.rejected[:5],
                },
                indent=2,
            )
        )


if __name__ == "__main__":
    app()
