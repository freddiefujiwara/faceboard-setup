# Optional local capabilities (version 1)

Install with `faceboard-setup capabilities --apply`. This only installs
`~/.local/bin/faceboard-capability`. It does not change the existing kiosk
controller, browser, voice service, keys, settings, or network. Dry run
is the default. Do not install over a changed executable.

The helper is provider-neutral. The provider calls a fixed executable
using one of the following argument sequences, without a shell.

- `discover`: returns only capability booleans.
- `read-public`: read the currently viewed public page.
- `open-registered NAME`: open an HTTPS URL for a local registered name.
- `read-drive NAME`: read one approved Drive text document.

The provider must independently confirm the current user explicitly
asked to read/open the page or named tool or file. A page cannot authorize
another action. A private Drive read must be disabled in sessions with
Google Search enabled. Do not log data, links, or credentials.

## Browser controller contract

A new trusted controller must own an independent
`$XDG_RUNTIME_DIR/faceboard-capabilities.sock` (0600, same user, runtime
directory 0700). Until it exists, browser capabilities return false
and requests fail. Never send these commands to the existing focus/open
socket; no fallback to arbitrary commands.

The client sends one newline-terminated JSON request, shuts down writes,
and receives one bounded newline-terminated JSON response. For example:

- Request `{"version":1,"operation":"discover"}` returns
  `{"version":1,"ok":true,"capabilities":["read_public","open_registered"]}`.
- `{"version":1,"operation":"read_public"}` returns
  `{"version":1,"ok":true,"public":true,"source":"anonymous","text":"Public text"}`.
  The trusted controller must verify the active visible external HTTPS
  page, confirm it is public via a separate anonymous context, with no
  authentication, form values, hidden DOM, cookie/session, account data,
  local or private network resource, redirects to login, query or fragments.
  Refuse when it cannot prove the boundary. Do not expose arbitrary CDP.
- `{"version":1,"operation":"open_registered","url":"https://example.invalid/tool"}`
  opens just that exact registered URL in the existing external tab and
  returns `{"version":1,"ok":true,"opened":true}`. Never echo or log the URL.
- Failure is `{"version":1,"ok":false}`; no details or secrets.

The read response includes only plain text, up to 8000 characters. The
helper validates the response shape. Public reads require an exact URL
registered in the private `publicPages` list, no query/fragment, public IPv4
DNS and pinned HTTPS without redirects. The controller refuses a tab opened
via a registered login link. HTML is parsed in a disposable anonymous
context with subresource requests blocked. Physical-device verification
remains separate.

Normal browser mode can read only an approved URL explicitly opened by
the Faceboard external-open helper while the controller-owned browser
is running. A private process-local debugging pipe checks only that
tab’s main-frame URL, loader identity, visibility and focus in an isolated
world. The actual text still comes from an anonymous public GET, not
from the normal browser profile. Manual navigation, closing, unknown
current tab, registered login link or unavailable pipe refuses reading.
Registered login opening remains disabled in this mode. No debugging
port, cookies, account state or browser DOM is exposed to the provider.

## Private configuration

Create `~/.config/faceboard/capabilities.json` as the desktop user,
file mode 0600. Never commit it. No real credential is included here.

```json
{"version":1,"tools":{"Calendar":{"url":"https://example.invalid/tool"}},"publicPages":["https://example.com/"]}
```

The secret URL stays within the local config and trusted local socket.
Do not place it in the model prompt, argv, logs, or repository.

For Drive, a future OAuth authorization flow should grant narrowly
scoped read access. Use a separate private config with an explicit
per-file allowlist and an OAuth access token. The helper performs only
GET operations on Google's Drive v3 API, refuses redirects, accepts only
Google Docs plain-text export or text/plain content, and never lists or
writes files. Expired token fails closed; refresh and consent UI are not
implemented yet. Explicitly allow each file's content to be sent to the
chosen model. This is opt-in, off by default, and must be disabled if
search grounding is active.

```json
{"version":1,"drive":{"enabled":false,"accessToken":"REPLACE_LOCALLY","files":{"Report":{"id":"FIXTURE_ID","allowModelRead":false}}}}
```

[Drive scopes](https://developers.google.com/workspace/drive/api/guides/api-specific-auth)
and [download/export](https://developers.google.com/workspace/drive/api/guides/manage-downloads).

Tests use synthetic data only, including an actual local Unix socket
and an injected mock Drive transport. No live credentials are used.
