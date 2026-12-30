"""Legacy CLI for management.build_scene_library."""

if __name__ == "__main__":
    import runpy

    runpy.run_module("management.build_scene_library", run_name="__main__")
else:
    from management.build_scene_library import (
        GLYPHS,
        LABELS,
        REVIEW,
        TEXTURES,
        U,
        assemble,
        gate_name,
        layout_id,
        lead_graph,
        main,
        normalize,
        number_for,
        read_mesh,
        read_numbers,
        read_pads,
        rects,
        require,
        texture_rows,
        verify_fleet,
    )

    __all__ = [
        "GLYPHS",
        "LABELS",
        "REVIEW",
        "TEXTURES",
        "U",
        "assemble",
        "gate_name",
        "layout_id",
        "lead_graph",
        "main",
        "normalize",
        "number_for",
        "read_mesh",
        "read_numbers",
        "read_pads",
        "rects",
        "require",
        "texture_rows",
        "verify_fleet",
    ]
