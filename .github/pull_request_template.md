## What changed

## Why

## Checks

- [ ] Fast tests pass (`cd prototype && .venv/bin/python -m pytest -q`)
- [ ] Golden dataset validates (`cd prototype && .venv/bin/python -m evals validate --golden evals/golden`)
- [ ] No personal Library data, tokens, certificates, model files or private paths added
- [ ] Network/cloud behaviour is unchanged or documented in `SECURITY.md` and the egress log
- [ ] Commits are signed off (`git commit -s`, DCO)
