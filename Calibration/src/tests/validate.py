"""Legacy CLI for tests.validation.validate."""

if __name__ == "__main__":
    import runpy

    runpy.run_module("tests.validation.validate", run_name="__main__")
else:
    from tests.validation.validate import (
        DT,
        aircraft_checks,
        apply,
        check_stops,
        records,
        verify,
    )

    __all__ = ["DT", "aircraft_checks", "apply", "check_stops", "records", "verify"]
