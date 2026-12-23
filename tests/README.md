# Tests

Run the full suite from the repository root:

```sh
python3 -m unittest discover -s tests -t . -v
```

The tests use only the standard library `unittest`. See
[`docs/testing.md`](../docs/testing.md) for the test layout, the e2e suites,
test isolation, and how to add tests.
