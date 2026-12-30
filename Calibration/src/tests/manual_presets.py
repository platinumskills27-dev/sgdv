"""Legacy CLI for management.manual_presets."""

if __name__ == "__main__":
    import runpy

    runpy.run_module("management.manual_presets", run_name="__main__")
else:
    from management.manual_presets import (
        AIRPORTS,
        MANUAL,
        ROOT,
        build,
        checksums,
        directory,
        outputs,
        page,
        snapshot,
    )

    __all__ = [
        "AIRPORTS",
        "MANUAL",
        "ROOT",
        "build",
        "checksums",
        "directory",
        "outputs",
        "page",
        "snapshot",
    ]
