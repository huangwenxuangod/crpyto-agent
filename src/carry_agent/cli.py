import typer
from rich.console import Console
from rich.table import Table

from .bitget import BitgetPublicClient
from .bitget_auth import check_demo_credentials
from .config import Settings
from .models import Opportunity, RunEvidence
from .pipeline import run_once
from .strategy import FundingCarryStrategy

app = typer.Typer(no_args_is_help=True)
console = Console()


def _table(opportunities: list[Opportunity], limit: int) -> Table:
    table = Table(title="Bitget funding carry candidates")
    table.add_column("Symbol")
    table.add_column("Decision")
    table.add_column("Pool")
    table.add_column("Funding")
    table.add_column("Basis")
    table.add_column("Spot volume")
    table.add_column("Perp volume")
    table.add_column("Reason")
    for item in opportunities[:limit]:
        snapshot = item.snapshot
        table.add_row(
            snapshot.symbol,
            item.decision.value,
            item.pool_status.value,
            f"{snapshot.funding_rate * 100:.4f}%",
            f"{snapshot.basis_pct:.4f}%",
            f"{snapshot.spot_volume_usdt:,.0f}",
            f"{snapshot.perp_volume_usdt:,.0f}",
            item.reasons[0],
        )
    return table


@app.command()
def scan(limit: int = 20) -> None:
    """Read public Bitget markets and rank carry candidates."""
    settings = Settings()
    with BitgetPublicClient() as client:
        snapshots = client.market_snapshots()
    opportunities = FundingCarryStrategy(settings).rank(snapshots)
    console.print(_table(opportunities, limit))


@app.command("run-once")
def run_once_command(limit: int = 20) -> None:
    """Run the full paper loop once and write evidence logs."""
    evidence: RunEvidence = run_once(Settings())
    console.print(_table(evidence.opportunities, limit))
    console.print(
        f"scanned={evidence.scanned_markets} "
        f"accepted={evidence.accepted_markets} orders={len(evidence.orders)}"
    )


@app.command("check-connections")
def check_connections() -> None:
    """Check configured services without printing secrets or balances."""
    settings = Settings()
    with BitgetPublicClient() as client:
        snapshots = client.market_snapshots()
    console.print(f"[green]Bitget public API OK[/green] ({len(snapshots)} paired markets)")

    ok, message = check_demo_credentials(settings)
    color = "green" if ok else "red"
    console.print(f"[{color}]{message}[/{color}]")

    if settings.getagent_access_key:
        console.print("[green]GetAgent access key is configured[/green]")
    else:
        console.print("[red]GetAgent access key is missing[/red]")
