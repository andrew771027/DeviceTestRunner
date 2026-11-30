from typing import NoReturn


def raise_failures(errors: list[tuple[str, BaseException]]) -> NoReturn:
    for phase, exc in errors:
        exc.add_node(f"Device Test Runner phase: {phase}")

    if len(errors) == 1:
        raise errors[0][1]

    raise BaseExceptionGroup(
        "Device Test Runner execution/finalization failures",
        [exc for _, exc in errors],
    )
