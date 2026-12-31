import io


def fail_write_midway(monkeypatch, target):
    real_open = io.open

    class InterruptedWrite:
        def __init__(self, handle):
            self.handle = handle

        def __enter__(self):
            return self

        def __exit__(self, *args):
            return self.handle.__exit__(*args)

        def write(self, value):
            self.handle.write(value[: max(1, len(value) // 2)])
            raise OSError("interrupted write")

        def __getattr__(self, name):
            return getattr(self.handle, name)

    def interrupted_open(file, mode="r", *args, **kwargs):
        handle = real_open(file, mode, *args, **kwargs)
        if "w" in mode and (isinstance(file, int) or str(file) == str(target)):
            return InterruptedWrite(handle)
        return handle

    monkeypatch.setattr(io, "open", interrupted_open)
