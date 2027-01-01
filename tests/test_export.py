import asyncio

from scripts.export_commands import GROUPS, OUTPUT, export_commands, find_commands


def test_every_command_is_on_the_website() -> None:
    found = find_commands()
    assert sorted(name for names in GROUPS.values() for name in names) == sorted(found)
    assert all(command.help for _, command in found.values())


def test_commands_json_is_up_to_date() -> None:
    expected = asyncio.run(export_commands())
    assert OUTPUT.read_text(encoding="utf-8") == expected, "Run: uv run python -m scripts.export_commands"
