# `__main__.py`

Allows running the package directly:

```sh
python3 -m crdforge_py
```

## How it works

```python
from .cli import main

if __name__ == "__main__":
    main()
```

It calls the same `main()` used by the installed `crdforge` console script, so
all commands and options behave the same.

Use it from a source checkout with `PYTHONPATH=python`.
