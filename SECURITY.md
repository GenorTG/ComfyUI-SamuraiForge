# Security

Samurai Forge runs inside ComfyUI, which has no authentication and is often reachable on a LAN or a
Tailscale network. The pack is built so that the powerful parts stay on the machine that runs ComfyUI.

## API profiles

- Profile keys are stored encrypted in `models/SamuraiForge/writer_api_profiles.json`; the encryption
  secret is `models/SamuraiForge/api_profiles.key` (mode 0600).
- The profile listing served to the browser **never contains the key**. It reports `has_key` only.
  A workflow stores the profile name and a `*****` mask, and the server fills in the real key when it
  makes the request.
- A saved key is only sent to the address that was saved with it. If a request names a different
  endpoint, the key is withheld instead of being forwarded.
- A key typed into a workflow by an older version is moved into a profile when the workflow is opened, and
  again before a run is queued, so the history and the metadata of saved pictures do not hold it.
- `GET /samuraiforge/v2/api-profiles/env`, which reads the plaintext key from `.env.katannaapi`, is
  restricted to a loopback caller.

## Writing through an external endpoint

The writer calls an HTTP endpoint only when the Prompt Writer's backend is set to `api`, and the sidebar
chat only when an API profile is picked as its model. The address comes from the node or from the profile;
the key comes from the profile. Addresses on this machine and the local network are allowed, because local model
servers run there; link-local and cloud metadata addresses are refused. A redirect is followed on the same host
only, and of a failed request only the API's own error message is shown, never the page that came back. There is no telemetry, no usage reporting and no update check.
Models download from Hugging Face on first use.

## Chats

Sidebar chats are stored encrypted in `models/SamuraiForge/chats`, with the same secret as the API profiles.

## File access

File routes resolve under ComfyUI's own `input/`, `output/`, `user/` and `models/` folders and reject
paths that escape them. Model, LoRA and media pickers use ComfyUI's folder registry.

## Registry scanning

The Comfy registry's automated scan flags packs that make network requests (`any-network-requests`).
This pack does, by design, through the optional external writer. The scan also runs a bytecode /
dynamic-import rule that can match `importlib.import_module("comfy.ldm....")`, which the pack uses to
reach ComfyUI's own model modules. Neither is a vulnerability by itself; the registry review team
handles those versions by hand.

Report a problem through the repository's issue tracker.
