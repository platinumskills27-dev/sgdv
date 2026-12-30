"""Legacy CLI for management.check_stand_views."""

if __name__ == "__main__":
    import runpy

    runpy.run_module("management.check_stand_views", run_name="__main__")
else:
    from management.check_stand_views import bars, check, read_signs

    __all__ = ["bars", "check", "read_signs"]
