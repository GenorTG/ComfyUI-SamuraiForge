# Releasing a version

The registry id is `ComfyUI-PromptForge` (`[project] name` in `pyproject.toml`). Do not rename it: the
registry treats a new name as a new node, and existing installs stop getting updates.

## Checklist

1. **Bump the version.** Set `version` in `pyproject.toml` to a number that has no tag yet
   (`git tag --sort=-v:refname | head -1` shows the last one). A published version cannot be replaced.
2. **Update the templates.** `example_workflows/V2_*.json` are what users load for this version. With
   ComfyUI running the new code:
   - open each template, check every node loads without missing inputs or red links, and save it back
     blank (no prompt, no LoRAs enabled, no personal file names);
   - or run `python tools/workflows.py upgrade example_workflows/V2_<name>.json` (it reads node
     definitions from the running server, `--server`, or from `--object-info`).
   Templates must only use registered node types; `tests/test_pack.py` checks this.
3. **Check the docs.** `README.md` and `docs/NODES.md` list the registered nodes and the template files;
   update them if a node or template was added, renamed or removed.
4. **Run the checks.** `tests/dev.sh` (ruff, ESLint and pytest with ComfyUI's Python). The `tests/`
   folder is not in git, so this runs only locally; CI does not run the tests.
5. **Commit, tag and push.** Commit on `main`, then tag it `v<version>` (for example `v4.1.18`) and push
   the commit and the tag.
6. **Publish a GitHub release** from that tag. Do not mark it as a pre-release: pre-releases are skipped.

## What the release workflow does

`.github/workflows/publish_action.yml` runs on *release published* in `GenorTG/ComfyUI-SamuraiForge`:

1. **check**: fails unless the release tag equals `v` + the `pyproject.toml` version; compiles every
   Python file; parses every tracked `*.json` file; parses every `web/*.js` file as an ES module; runs
   `ruff check --select S102,S307,E702` (no `exec`, no `eval`, no `;`-joined statements, the patterns the
   registry scan flags).
2. **publish**: `Comfy-Org/publish-node-action@v1` uploads the version to the Comfy registry with the
   `REGISTRY_ACCESS_TOKEN` repository secret. Files listed in `.comfyignore` are left out of the package.

## After publishing

The registry scans every new version before Manager offers it. Check the status with:

```
python tools/registry.py status ComfyUI-PromptForge
python tools/registry.py watch ComfyUI-PromptForge --version <version>
```

A version can come back `Flagged`; see [REGISTRY.md](REGISTRY.md) for what the statuses mean and how to
read the reason.
