# Pytest collection and local dependency files

Run commands in this document from `golf-trading/` using the project interpreter.

## macOS offloaded files

On 2026-12-13, collection exceeded 120 seconds in this checkout. Individual
SQLAlchemy source reads took 0.45–0.96 seconds on their first read and less than
1 ms after being read. A metadata scan found 2,642 of 3,095 Python-related files
in `.venv` carrying macOS's `SF_DATALESS` flag (`0x40000000`, defined in the
local SDK's `sys/stat.h`). Tracked source and test files were already local.

This was a dependency-file retrieval delay during collection. It was not a
specific hanging test. Reading the dependency files brought them local; the
complete suite subsequently finished in 2.83 seconds and exposed four stale
replay hash baselines.

Check the environment without reading file contents:

```sh
PYTHONPATH=. .venv/bin/python - <<'PY'
from pathlib import Path
import sys

if sys.platform != "darwin":
    raise SystemExit("SF_DATALESS inspection applies to macOS only")
paths = [p for p in Path('.venv').rglob('*')
         if p.suffix in {'.py', '.pyc', '.so'} and p.is_file()]
missing = [p for p in paths if p.stat().st_flags & 0x40000000]
print(f'{len(missing)} of {len(paths)} Python dependency files are dataless')
PY
```

If files are dataless, make `.venv` available locally through Finder's download
controls, or read the affected files to fetch their contents. This read-only
example uses eight workers; interrupt it if retrieval makes no progress. It
does not change file contents, but can cause the storage provider to download
files. Its duration depends on that provider.

```sh
PYTHONPATH=. .venv/bin/python -u - <<'PY'
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import sys

if sys.platform != "darwin":
    raise SystemExit("SF_DATALESS inspection applies to macOS only")
paths = [p for p in Path('.venv').rglob('*')
         if p.suffix in {'.py', '.pyc', '.so'} and p.is_file()
         and p.stat().st_flags & 0x40000000]

def read_file(path):
    with path.open('rb') as stream:
        while stream.read(1024 * 1024):
            pass

with ThreadPoolExecutor(max_workers=8) as pool:
    for count, _ in enumerate(pool.map(read_file, paths), 1):
        if count % 100 == 0:
            print(f'Read {count}/{len(paths)} files', flush=True)
print(f'Completed {len(paths)} reads')
PY
```

Do not clear `SF_DATALESS` manually or remove provenance fields to make a replay
pass. Once required files are local, verify collection and execution:

```sh
PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=. .venv/bin/python -m pytest -p no:cacheprovider --collect-only -q
PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=. .venv/bin/python -m pytest tests/ -p no:cacheprovider -q --tb=short
```

## Replay hash baseline correction

Commit `5c647de` added `EdgeResult.vig_removed` to distinguish de-vigged matchup
probabilities from one-sided market probabilities. Four older replay fixtures
still pinned hashes from the earlier edge schema: FDR/posterior ticketing,
Phase 3 paper trading, default candidate generation, and risk edge sizing.

In a diagnostic process, excluding only that field from `EdgeResult`
serialization reproduced all four old baselines exactly. Refreshing their
expected hashes preserves the current provenance field, fixture inputs, and
economic assertions. It does not change production hash semantics.
