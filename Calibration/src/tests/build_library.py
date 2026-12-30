"""Legacy CLI for management.build_library."""

if __name__ == "__main__":
    import runpy

    runpy.run_module("management.build_library", run_name="__main__")
else:
    from management.build_library import build, template

    __all__ = ["build", "template"]
