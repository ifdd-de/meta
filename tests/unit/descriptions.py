"""Texts of descriptions for the tests."""

EVERY = ("proxy", "keycloak", "be", "ui", "schema", "type", "unit", "ct", "ts", "ts-api", "wf",
         "model")  # fmt: skip


def services(*names: str, **blocks: str) -> str:
    """The services of a description, a block each; ``be="ref: main"`` fills one block.

    Without names: every service except lab.
    """
    filled = {name.replace("_", "-"): block for name, block in blocks.items()}
    listed = dict.fromkeys([*(names or EVERY), *filled])
    lines = (f"  {name}: {{{filled.get(name, '')}}}\n" for name in listed)
    return "services:\n" + "".join(lines)
