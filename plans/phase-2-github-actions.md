# Phase 2: GitHub Actions CI

## Goal

Set up GitHub Actions for continuous integration with Zig and Python tests.

## Tasks

- [ ] Create `.github/workflows/ci.yml`
- [ ] Configure Zig build and test job
  - Install Zig (use setup-zig action)
  - Run `zig build`
  - Run `zig build test`
- [ ] Configure Python test job
  - Set up Python 3.12
  - Install dependencies with pixi or uv
  - Run pytest with coverage
  - Run ruff format check
  - Run ruff lint check
  - Run ty type check
- [ ] Add test data handling
  - Include test_data directory or download sample files
  - Ensure 1crn.cif is available for integration tests
- [ ] Configure matrix builds (optional)
  - Multiple Zig versions (0.13.0, 0.14.0)
  - Multiple Python versions (3.11, 3.12)
  - Multiple OS (ubuntu-latest, macos-latest)
- [ ] Add status badge to README

## Workflow Structure

```yaml
name: CI

on:
  push:
    branches: [main]
  pull_request:
    branches: [main]

jobs:
  zig-build:
    runs-on: ubuntu-latest
    steps:
      - uses: actions/checkout@v4
      - uses: goto-bus-stop/setup-zig@v2
        with:
          version: 0.13.0
      - run: zig build
      - run: zig build test

  python-test:
    runs-on: ubuntu-latest
    needs: zig-build
    steps:
      - uses: actions/checkout@v4
      - uses: goto-bus-stop/setup-zig@v2
        with:
          version: 0.13.0
      - run: zig build  # Build dssp_zig binary
      - uses: actions/setup-python@v5
        with:
          python-version: '3.12'
      - run: pip install uv
      - run: cd python && uv sync
      - run: cd python && uv run pytest --cov
      - run: cd python && uv run ruff check .
      - run: cd python && uv run ruff format --check .
```

## Notes

- Python tests depend on Zig build (need dssp_zig binary)
- Test data (1crn.cif) must be available
- Consider caching Zig and Python dependencies

---
- [ ] **DONE** - Phase complete
