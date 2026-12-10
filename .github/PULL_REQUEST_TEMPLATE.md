## Summary

- Closes #
- Briefly describe what changed and why.

## Verification

```bash
python3 -m unittest discover -s tests -v
./install.sh --all --dry-run
```

## Checklist

- [ ] Scoped to a single issue / logical change
- [ ] Commits are signed off with DCO (`git commit -s`)
- [ ] No new external runtime dependencies added (Python 3.10+ stdlib and Bash only)
- [ ] Unit tests added or updated under `tests/`
- [ ] `LICENSE` was not modified
- [ ] No external URLs or unresolved `{{PLUGIN_DIR}}` placeholders added to Agensi.io skill packages
- [ ] Security self-check: no `shell=True` with untrusted/LLM input and no secrets printed or committed
