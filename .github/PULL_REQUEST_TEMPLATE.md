<!--
Thanks for contributing. Keep this pull request focused on one problem. Remove
secrets, prompts, customer data, and internal addresses from logs and examples.
-->

## Summary

<!-- What changed and why? Link the operational problem, issue, or alert. -->

## Type of change

- [ ] Bug fix
- [ ] New feature or metric coverage
- [ ] Documentation or example
- [ ] Test or CI improvement
- [ ] Refactor with no behavior change

## Verification

<!-- Paste the commands you ran and the relevant result. -->

```bash
uv run ruff check .
uv run ruff format --check .
uv run pytest -m "not integration and not gpu" -q
```

- Integration or GPU checks (if any, with the environment used):

## Checklist

- [ ] The change is limited to the stated problem and keeps rendering deterministic.
- [ ] New configuration fields have strict validation, defaults, and invalid-input tests.
- [ ] Dashboard and alert changes use real upstream metrics and update `docs/metrics.md` when needed.
- [ ] Alert changes include `expr`, `for`, severity/component labels, annotations, and a runbook anchor in `docs/alerts.md`.
- [ ] `CHANGELOG.md` is updated for user-visible code or test changes.
- [ ] `examples/generated/` is regenerated when renderer output changes.
- [ ] No secret, default password, prompt, or customer data is committed.
- [ ] Documentation and examples match the new behavior.

## Related issues

<!-- Use "Closes #123" when applicable. Security reports should not be linked publicly. -->
