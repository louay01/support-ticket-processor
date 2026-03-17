from __future__ import annotations

import json
import sys
from typing import Optional

import typer
from rich.console import Console
from rich.panel import Panel
from rich.table import Table
from rich import box

from ticket_processor.config import get_settings
from ticket_processor.dedup import create_dedup_store
from ticket_processor.llm_client import LLMClient, LLMParseError
from ticket_processor.review_queue import ReviewQueue
from ticket_processor.router import RoutingEngine
from ticket_processor.classifier import TicketClassifier
from ticket_processor.batch import BatchProcessor
from ticket_processor.schemas import (
    BatchOptions,
    ProcessedTicket,
    TicketInput,
    TicketSeverity,
)

app = typer.Typer(help="Support Ticket Processor CLI", no_args_is_help=True)
console = Console()

_SEVERITY_COLORS = {
    TicketSeverity.CRITICAL: "bold red",
    TicketSeverity.HIGH: "bold yellow",
    TicketSeverity.MEDIUM: "yellow",
    TicketSeverity.LOW: "green",
}


def _build_classifier() -> TicketClassifier:
    settings = get_settings()
    return TicketClassifier(
        llm_client=LLMClient(settings),
        router=RoutingEngine(settings.routing_config_path),
        dedup_store=create_dedup_store(settings),
        review_queue=ReviewQueue(settings),
        settings=settings,
    )


def _print_result(result: ProcessedTicket) -> None:
    analysis = result.analysis
    severity_color = _SEVERITY_COLORS.get(analysis.severity, "white")

    # ── Classification ────────────────────────────────────────────────────────
    info = Table(show_header=False, box=box.SIMPLE, padding=(0, 1))
    info.add_column("Field", style="bold cyan", no_wrap=True)
    info.add_column("Value")
    info.add_row("Ticket ID", result.ticket_id)
    info.add_row("Category", analysis.category.value.upper())
    info.add_row("Severity", f"[{severity_color}]{analysis.severity.value.upper()}[/{severity_color}]")
    info.add_row("Confidence", f"{analysis.confidence:.0%}  — {analysis.confidence_reasoning}")
    info.add_row("Team", result.assigned_team)
    info.add_row("Queue", result.assigned_queue)
    info.add_row("Duration", f"{result.processing_duration_ms} ms")
    info.add_row("Duplicate", "YES → " + (result.duplicate_of or "") if result.is_duplicate else "No")
    info.add_row(
        "Human Review",
        f"[bold red]YES ({', '.join(result.review_reasons)})[/bold red]"
        if result.requires_human_review
        else "[green]Not required[/green]",
    )
    console.print(Panel(info, title="[bold]Classification & Routing[/bold]", border_style="blue"))

    # ── Extracted fields ──────────────────────────────────────────────────────
    ef = analysis.extracted_fields
    fields_table = Table(show_header=False, box=box.SIMPLE, padding=(0, 1))
    fields_table.add_column("Field", style="bold cyan", no_wrap=True)
    fields_table.add_column("Value")
    if ef.affected_product:
        fields_table.add_row("Product", ef.affected_product)
    if ef.user_id:
        fields_table.add_row("User ID", ef.user_id)
    if ef.account_number:
        fields_table.add_row("Account #", ef.account_number)
    if ef.error_codes:
        fields_table.add_row("Error codes", ", ".join(ef.error_codes))
    if ef.environment:
        fields_table.add_row("Environment", ef.environment)
    if ef.billing_amount is not None:
        fields_table.add_row("Billing amt", f"${ef.billing_amount:.2f}")
    if ef.invoice_number:
        fields_table.add_row("Invoice #", ef.invoice_number)
    if ef.urgency_signals:
        fields_table.add_row("Urgency signals", ", ".join(ef.urgency_signals))
    if ef.reproduction_steps:
        for i, step in enumerate(ef.reproduction_steps, 1):
            fields_table.add_row(f"Step {i}", step)
    if analysis.tags:
        fields_table.add_row("Tags", "  ".join(f"[dim]#{t}[/dim]" for t in analysis.tags))
    console.print(Panel(fields_table, title="[bold]Extracted Fields[/bold]", border_style="cyan"))

    # ── Response draft ────────────────────────────────────────────────────────
    console.print(
        Panel(
            analysis.response_draft,
            title="[bold]Proposed Response Draft[/bold]",
            border_style="green",
        )
    )

    # ── Internal summary ──────────────────────────────────────────────────────
    console.print(
        Panel(
            analysis.summary,
            title="[bold]Internal Summary[/bold]",
            border_style="dim",
        )
    )


@app.command()
def process(
    subject: str = typer.Option(..., "--subject", "-s", help="Ticket subject line"),
    body: str = typer.Option(..., "--body", "-b", help="Ticket body text"),
    email: str = typer.Option(..., "--email", "-e", help="Customer email address"),
    ticket_id: Optional[str] = typer.Option(None, "--id", help="Optional ticket ID"),
    skip_dedup: bool = typer.Option(False, "--skip-dedup", help="Skip deduplication check"),
    output_json: bool = typer.Option(False, "--json", help="Print raw JSON output instead"),
) -> None:
    """Process a single support ticket."""
    kwargs = {"subject": subject, "body": body, "customer_email": email}
    if ticket_id:
        kwargs["ticket_id"] = ticket_id

    ticket = TicketInput(**kwargs)
    classifier = _build_classifier()

    with console.status("[bold green]Processing ticket...[/bold green]"):
        try:
            result = classifier.process(ticket, skip_dedup=skip_dedup)
        except LLMParseError as exc:
            console.print(f"[bold red]Error:[/bold red] LLM failed: {exc}")
            raise typer.Exit(1)

    if output_json:
        console.print_json(result.model_dump_json(indent=2))
    else:
        _print_result(result)


@app.command()
def batch(
    file: str = typer.Argument(..., help="Path to .csv, .json, or .jsonl file"),
    skip_dedup: bool = typer.Option(False, "--skip-dedup"),
    output: Optional[str] = typer.Option(None, "--output", "-o", help="Write results to JSON file"),
) -> None:
    """Process a batch of tickets from a file."""
    classifier = _build_classifier()
    settings = get_settings()
    processor = BatchProcessor(classifier, settings)
    options = BatchOptions(skip_dedup=skip_dedup)

    with console.status(f"[bold green]Processing batch from {file}...[/bold green]"):
        try:
            result = processor.process_file(file, options)
        except (ValueError, FileNotFoundError) as exc:
            console.print(f"[bold red]Error:[/bold red] {exc}")
            raise typer.Exit(1)

    console.print(
        f"[bold]Batch complete:[/bold] {result.succeeded}/{result.total} succeeded, "
        f"{result.failed} failed in {result.duration_ms} ms"
    )

    if result.errors:
        console.print("\n[bold red]Errors:[/bold red]")
        for err in result.errors:
            console.print(f"  • {err.ticket_id}: {err.error}")

    if output:
        with open(output, "w", encoding="utf-8") as f:
            f.write(result.model_dump_json(indent=2))
        console.print(f"\n[dim]Results written to {output}[/dim]")


@app.command()
def queue(
    action: str = typer.Argument("list", help="list | count | remove"),
    ticket_id: Optional[str] = typer.Option(None, "--id", help="Ticket ID (for remove)"),
) -> None:
    """Inspect or manage the human review queue."""
    settings = get_settings()
    rq = ReviewQueue(settings)

    if action == "list":
        items = rq.list_items()
        if not items:
            console.print("[dim]Review queue is empty.[/dim]")
            return
        for item in items:
            severity_color = _SEVERITY_COLORS.get(item.ticket.analysis.severity, "white")
            console.print(
                f"  [{severity_color}]{item.ticket.analysis.severity.value.upper()}[/{severity_color}]"
                f"  [bold]{item.ticket.ticket_id}[/bold]"
                f"  {item.ticket.input.subject[:60]}"
                f"  [dim]({', '.join(item.reasons)})[/dim]"
            )

    elif action == "count":
        console.print(f"Review queue: [bold]{rq.count()}[/bold] items")

    elif action == "remove":
        if not ticket_id:
            console.print("[bold red]Error:[/bold red] --id is required for remove")
            raise typer.Exit(1)
        found = rq.remove(ticket_id)
        if found:
            console.print(f"[green]Removed ticket {ticket_id} from review queue.[/green]")
        else:
            console.print(f"[yellow]Ticket {ticket_id} not found in review queue.[/yellow]")

    else:
        console.print(f"[bold red]Unknown action:[/bold red] {action}. Use list, count, or remove.")
        raise typer.Exit(1)


if __name__ == "__main__":
    app()
