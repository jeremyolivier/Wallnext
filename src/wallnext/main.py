import sys
from datetime import datetime
from pathlib import Path
from typing import Annotated

import typer
from rich.table import Table

from wallnext import config as cfg
from wallnext import i18n, sources
from wallnext.console import console, err_console
from wallnext.exceptions import WallnextError
from wallnext.i18n import _
from wallnext.refresh import logger, refresh, setup_file_logging
from wallnext.system import scheduler

# Before the command definitions: their help strings translate at import time.
i18n.init(cfg.load().language)

app = typer.Typer(pretty_exceptions_enable=False)

DirOption = Annotated[
    Path | None,
    typer.Option(
        "--dir",
        "-d",
        help=_("Directory where wallpapers are saved. [default: from config]"),
    ),
]


@app.callback(invoke_without_command=True)
def default(ctx: typer.Context):
    # Launched without a command (e.g. double-click): open the settings window.
    if ctx.invoked_subcommand is None:
        from wallnext import gui  # lazy: keeps Qt out of the scheduled runs

        gui.run()


def _fail(e: WallnextError) -> typer.Exit:
    err_console.print(f"[bold red]{_('Error:')}[/bold red] {e}")
    return typer.Exit(1)


@app.command(help=_("Set a random wallpaper as desktop background."))
def set_random(dir: DirOption = None):
    # Also the scheduled task's entry point: it has no console, so the outcome
    # is recorded in the log file.
    setup_file_logging()
    settings = cfg.load()
    try:
        dest = refresh(settings, dir or settings.download_dir)
    except WallnextError as e:
        logger.warning("Refresh failed: %s", e)
        raise _fail(e)
    logger.info("Wallpaper set: %s", dest.name)
    console.print(f"[green]✓[/green] {_('Wallpaper set:')} [cyan]{dest}[/cyan]")
    if origin := sources.identify(dest):
        console.print(f"{_('Page:')} [cyan]{origin[1]}[/cyan]")


schedule_app = typer.Typer(
    help=_("Refresh the wallpaper automatically, in the background.")
)
app.add_typer(schedule_app, name="schedule")


@schedule_app.command(help=_("Refresh at logon and every configured interval."))
def install():
    try:
        exe = scheduler.install(cfg.load().interval_seconds)
    except WallnextError as e:
        raise _fail(e)
    console.print(f"[green]✓[/green] {_('Schedule installed')} ([cyan]{exe}[/cyan]).")


@schedule_app.command(help=_("Remove the scheduled task."))
def uninstall():
    try:
        scheduler.uninstall()
    except WallnextError as e:
        raise _fail(e)
    console.print(f"[green]✓[/green] {_('Schedule removed.')}")


@schedule_app.command(
    help=_("Resume scheduled refreshes and change the wallpaper now.")
)
def start():
    try:
        scheduler.start()
    except WallnextError as e:
        raise _fail(e)
    console.print(f"[green]✓[/green] {_('Refreshes resumed.')}")


@schedule_app.command(help=_("Pause scheduled refreshes."))
def stop():
    try:
        scheduler.stop()
    except WallnextError as e:
        raise _fail(e)
    console.print(f"[green]✓[/green] {_('Refreshes paused.')}")


if sys.platform != "win32":

    @schedule_app.command(hidden=True)
    def logon():
        # Run by the desktop's autostart entry, see system.linux.scheduler.
        try:
            scheduler.logon()
        except WallnextError as e:
            raise _fail(e)


@schedule_app.command(help=_("Show the scheduled task status."))
def status():
    if not scheduler.is_installed():
        console.print(
            _("Schedule not installed — run")
            + " [cyan]wallnext schedule install[/cyan]."
        )
        return
    try:
        s = scheduler.status()
    except WallnextError as e:
        raise _fail(e)

    def when(moment: datetime | None) -> str:
        return f"{moment:%Y-%m-%d %H:%M:%S}" if moment else "—"

    if s.last_result is None:
        result = "—"
    elif s.last_result == 0:
        result = f"[green]{_('success')}[/green]"
    else:
        result = (
            f"[red]{_('failed (code {code})').format(code=hex(s.last_result))}[/red]"
            f" — {_('see')} {cfg.log_path()}"
        )

    table = Table.grid(padding=(0, 2))
    table.add_row(_("State"), s.state.name.lower())
    table.add_row(_("Command"), s.command)
    table.add_row(_("Last run"), when(s.last_run))
    table.add_row(_("Last result"), result)
    table.add_row(_("Next run"), when(s.next_run))
    console.print(table)


def main():
    # Windows starts screensavers (wallnext.scr) with /s, /p <window> or /c.
    windows_args = sys.platform == "win32" and len(sys.argv) > 1
    mode = sys.argv[1][:2].lower() if windows_args else ""
    if mode == "/s":
        from wallnext.screensaver.show import run  # lazy: Qt only when needed

        run()
    elif mode == "/p":
        pass  # no live preview: Windows leaves its preview area blank
    elif mode == "/c":
        from wallnext import gui

        gui.run(page=_("Home"))
    elif sys.platform == "win32":
        app()
    else:
        app(prog_name="wallnext")  # the Linux executable is wallnext.bin


if __name__ == "__main__":
    main()
