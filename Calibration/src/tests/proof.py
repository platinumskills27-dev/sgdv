"""Legacy CLI for tests.validation.proof."""

if __name__ == "__main__":
    import runpy

    runpy.run_module("tests.validation.proof", run_name="__main__")
else:
    from tests.validation.proof import (
        AX,
        BLUE,
        GRAY,
        GRID,
        GT,
        INK,
        OBS,
        TAG,
        arrows,
        background,
        font,
        line,
        paint_mapping,
        project_axes,
        render,
        text,
        xy,
    )

    __all__ = [
        "AX",
        "BLUE",
        "GRAY",
        "GRID",
        "GT",
        "INK",
        "OBS",
        "TAG",
        "arrows",
        "background",
        "font",
        "line",
        "paint_mapping",
        "project_axes",
        "render",
        "text",
        "xy",
    ]
