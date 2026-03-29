"""Main entry point for ENG Word Collector."""
from __future__ import annotations
import logging
import sys
from pathlib import Path

import click

from .config_loader import RuntimeConfig
from .pipeline import Pipeline


def setup_logging(level: str = "INFO"):
    logging.basicConfig(
        level=getattr(logging, level.upper(), logging.INFO),
        format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
        handlers=[
            logging.StreamHandler(sys.stdout),
        ],
    )


@click.group()
@click.option("--config-dir", default="config", help="Config directory path")
@click.option("--log-level", default="INFO", help="Logging level")
@click.pass_context
def cli(ctx, config_dir, log_level):
    """ENG Word Collector - Large-scale English token collection system."""
    setup_logging(log_level)
    ctx.ensure_object(dict)
    ctx.obj["config_dir"] = config_dir
    ctx.obj["log_level"] = log_level


@cli.command()
@click.pass_context
def collect(ctx):
    """Run the full collection pipeline (incremental)."""
    config = RuntimeConfig(ctx.obj["config_dir"])
    pipeline = Pipeline(config)
    pipeline.run()


@cli.command()
@click.pass_context
def status(ctx):
    """Show current collection status."""
    import json
    config = RuntimeConfig(ctx.obj["config_dir"])
    history_path = config.resolve_path("harvest_history")
    if history_path.exists():
        with open(history_path) as f:
            history = json.load(f)
        click.echo(f"Harvest history ({len(history)} sources):")
        for sid, info in history.items():
            click.echo(f"  {sid}: done={info.get('last_done_at', 'never')}")
    else:
        click.echo("No harvest history found.")

    warehouse = config.resolve_path("warehouse")
    if warehouse.exists():
        total_files = list(warehouse.rglob("*.parquet"))
        click.echo(f"Warehouse: {len(total_files)} Parquet shard files")

    catalog = config.resolve_path("catalog") / "catalog.duckdb"
    if catalog.exists():
        try:
            import duckdb
            conn = duckdb.connect(str(catalog), read_only=True)
            rows = conn.execute("SELECT COUNT(*) FROM runs").fetchone()
            click.echo(f"Catalog: {rows[0]} completed runs")
            conn.close()
        except Exception:
            pass


@cli.command()
@click.argument("source_id", required=False)
@click.pass_context
def reset(ctx, source_id):
    """Reset harvest history for a source (or all)."""
    import json
    config = RuntimeConfig(ctx.obj["config_dir"])
    history_path = config.resolve_path("harvest_history")
    if not history_path.exists():
        click.echo("No history to reset.")
        return
    with open(history_path) as f:
        history = json.load(f)
    if source_id:
        if source_id in history:
            del history[source_id]
            click.echo(f"Reset: {source_id}")
        else:
            click.echo(f"Not found: {source_id}")
    else:
        history = {}
        click.echo("Reset all history.")
    with open(history_path, "w") as f:
        json.dump(history, f, indent=2)


@cli.command()
@click.pass_context
def seed_build(ctx):
    """Run seed build (Phase 1: Wiktionary, Kaikki, SCOWL, WordNet, Wikipedia)."""
    config = RuntimeConfig(ctx.obj["config_dir"])
    # Enable only seed sources
    pipeline = Pipeline(config)
    # Filter to seed sources only
    sources = pipeline.source_loader.load_sources()
    seed_ids = {"wiktionary_en", "kaikki_en", "scowl_wordlist", "wordnet_31", "wikipedia_en_titles"}
    targets = [s for s in sources if s.id in seed_ids and s.enabled]
    logger = logging.getLogger(__name__)
    logger.info(f"[SEED] Running seed build for {len(targets)} sources")
    for src in targets:
        try:
            pipeline._process_source(src)
        except Exception as e:
            logger.error(f"[SEED] {src.id} failed: {e}")
    pipeline.store.flush_all()
    pipeline.run_stats.finished_at = __import__("time").time()
    pipeline._finalize()


def main():
    cli()


if __name__ == "__main__":
    main()
