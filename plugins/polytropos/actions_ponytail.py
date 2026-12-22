"""The Ponytail view's action [44] [59]: ponytail.set_level writes ponytail's default level, defaultMode in its
config.json, as a recorded file change, so uninstall puts the old level back. The other keys of the file stay.
docs/dev/ponytail.md is the contract."""

from pathlib import Path

from . import board, filechanges, ponytail, ponytail_card, state
from .actions import BadArgs, action
from .jobs import JobError


def _why_not(home: Path) -> str | None:
    if not ponytail.folder(home).is_dir():
        return "ponytail is not installed in this profile"
    env = ponytail_card.env_override(home)
    if env:
        return (f"PONYTAIL_DEFAULT_MODE={env['mode']} in {env['where']} sets the level, and it wins over config.json. "
                "Remove it there to choose the level here")
    return None


@action("ponytail.set_level", "Set ponytail's default level", "ponytail", slow=False,
        args={"level": ponytail_card.LEVELS}, available=_why_not)
def _set_level(args: dict, job) -> dict:
    from .cli import hermes_home  # the request's profile, as for every action
    level = args.get("level")
    if level is None:
        raise BadArgs(f"level must be one of: {', '.join(ponytail_card.LEVELS)}")
    home = hermes_home()
    path = ponytail_card.config_path()
    before = ponytail_card.level(home)["file"]["mode"]
    try:
        with state.lock():
            saved = state.load_state()
            filechanges.change(saved, str(home), path, level, key="defaultMode")
            state.save_state(saved)
    except state.Busy:
        raise JobError("Polytropos is installing, updating or changing settings in another command right now. Try "
                       "again when it ends") from None
    except ValueError as error:  # a config.json that is no JSON object: ponytail ignores it too
        raise JobError(f"{path} could not be changed: {error}. Fix or delete the file, then try again") from None
    except OSError as error:
        raise JobError(f"{path} could not be written ({type(error).__name__})") from None
    board.forget(("ponytail-card", str(home)))
    return {"level": level, "previous": before, "path": str(path)}
