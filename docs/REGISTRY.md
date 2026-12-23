# Comfy registry: versions, flags, and how to see them

The registry website shows your node's **installable** versions and hides the ones the automated
security scan held back. There is no "flagged" badge in the logged-in dashboard, so a release can sit
in limbo with no visible explanation. This page is the short version of how it works and how to check
it from a terminal.

## What the statuses mean

| Status | Meaning | What users get |
|---|---|---|
| `NodeVersionStatusPending` | the automated scan is still running | the version is not offered as latest yet |
| `NodeVersionStatusActive` | scanned and approved | this is what Manager installs |
| `NodeVersionStatusFlagged` | a scan finding or a manual review hold | installable, but never shown as "latest"; `install` may still resolve to it |
| `NodeVersionStatusBanned` | removed by moderation | Manager skips it and falls back to an older version |
| `NodeVersionStatusDeleted` | withdrawn | not installed |

ComfyUI-Manager asks the API for `versions?statuses=NodeVersionStatusActive`, which is why a Pending
or Flagged version simply does not appear in the Manager version picker or on the website.

## Why a version gets flagged

Two different things produce a flag:

1. **The automated scan** (`yara_scan`). It matches patterns, not intent. Common hits in this pack:
   - `python_network_operations` on any outbound HTTP call (the optional external writer). Tag:
     `any-network-requests`.
   - The same rule matching unrelated code that happens to contain words like `connect` — for
     example an audio `.connect()` in `web/samuraiforge_h3_long.js`. False positives are normal.
   - `python_environment_manipulation` on `os.getenv` / `os.environ` reads. `.comfyignore` keeps the
     developer scripts in `tools/` out of the package for this reason.
   - `python_bytecode_manipulation` on `importlib.import_module(...)`, which is how the pack reaches
     ComfyUI's own model modules.
2. **A human reviewer** (`policy-v0.10: ...`). These carry a message such as
   `arbitrary-file-read, information-disclosure` and are recorded with the reviewer's address.

Every scan hit flags the version, even at severity `info`. A flag is not a ban: the version stays
downloadable, and the publisher can request review.

## Reading the reason

The API hides the reason by default. There is an undocumented parameter that returns it:

```
GET https://api.comfy.org/nodes/<node-id>/versions?include_status_reason=true
```

`tools/registry.py` wraps this and the other endpoints:

```
python tools/registry.py status ComfyUI-PromptForge          # every version + one-line reason
python tools/registry.py reasons ComfyUI-PromptForge         # full findings for every version
python tools/registry.py reasons ComfyUI-PromptForge 4.1.3   # one version
python tools/registry.py info ComfyUI-PromptForge            # node summary, latest version
python tools/registry.py install ComfyUI-PromptForge         # what Manager would install now
python tools/registry.py nodes genortg                       # all nodes of a publisher
python tools/registry.py watch ComfyUI-PromptForge --version 4.1.3
```

Add `--json` to any of them for the raw payload (`status --json`, `reasons --json`, …).

Example of a real finding:

```
== 3.1.4  NodeVersionStatusFlagged
  - python_network_operations (yara_scan), severity info
    file: __init__.py:2107
    what: Detects network operations and potential data exfiltration patterns
    line: body = response.read().decode("utf-8", "replace")
    tags: any-network-requests
```

## Endpoints used

All public, no token needed:

| Endpoint | Returns |
|---|---|
| `GET /nodes/{id}` | node metadata, `latest_version` with its status |
| `GET /nodes/{id}/versions` | every version; `?statuses=NodeVersionStatusActive` filters, `?include_status_reason=true` adds the verdict |
| `GET /nodes/{id}/versions/{version}` | one version |
| `GET /nodes/{id}/install` | the version ComfyUI-Manager would install (newest non-banned) |
| `GET /publishers/{publisher}/nodes` | every node of a publisher |

The publisher API key used for publishing is only needed for `POST` endpoints (`comfy node publish`,
the GitHub Action). Reading status needs nothing.

## What to do about a flag

1. **Fix what is real.** Read the finding with `reasons`. A network-request hit for the optional
   writer is by design; an arbitrary-file-read or key-exposure finding is not, and should be fixed.
2. **Republish.** Pushing a new version re-runs the scan. `pyproject.toml` `version`, tag `v<version>`,
   publish a GitHub release; the release workflow publishes it.
3. **Ask for review.** Automated `any-network-requests` flags need a human: open an issue at
   `https://github.com/Comfy-Org/registry-backend/issues` or ask in the Comfy Org Discord
   `#security-review-council`. Include the node id, the versions, and what the network path is for.
   Then leave that version up: every new release starts as Pending again and makes the request out of date.
4. **Watch it.** `python tools/registry.py watch <node> --version <version>` prints the status when it
   changes.

A version already published cannot be edited. To warn users off a bad version, use
*More Actions → Deprecate* on the registry page; the version stays installable but shows a message.
