"""Legacy CLI for management.stand_views."""

if __name__ == "__main__":
    import runpy

    runpy.run_module("management.stand_views", run_name="__main__")
else:
    from management.stand_views import perp, plan, view

    __all__ = ["perp", "plan", "view"]
