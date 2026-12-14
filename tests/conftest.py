import os

# Tests exercise the live compute paths, not the shipped static serving cache
# (data/serving_cache.pkl), which would otherwise be served because the test DB
# matches its fingerprint. Set before any app/service import.
os.environ.setdefault("ABOJANI_DISABLE_SERVING_CACHE", "1")
