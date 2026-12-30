"""Legacy CLI for tests.validation.evaluate."""

if __name__ == "__main__":
    import runpy

    runpy.run_module("tests.validation.evaluate", run_name="__main__")
else:
    from tests.validation.evaluate import LIMITS, compare, reference

    __all__ = ["LIMITS", "compare", "reference"]
