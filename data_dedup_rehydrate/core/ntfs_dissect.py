def available():
    try:
        import dissect.ntfs.mft  # noqa: F401
        return True
    except Exception:
        return False


def require():
    if not available():
        raise RuntimeError("dissect.ntfs unavailable")
