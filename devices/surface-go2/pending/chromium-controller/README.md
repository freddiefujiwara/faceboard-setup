# Surface Chromium controller

The original unchanged controller was imported from the working Surface
device. Its baseline SHA-256 was:

```
4830ea48317a15b1d00b8a480b16d72b2424cd994bfbde84b77cc69418b22f47
```

It manages browser tabs via its established local socket and Chromium
remote debugging pipe. No account data, keys or profile are included.
The optional installer copies it to the known user path only if it is
missing; if it already exists and matches, nothing changes. A different
file is refused. The default is dry-run. No service is restarted.

```sh
bash devices/surface-go2/pending/chromium-controller/install.sh --dry-run
```

The new dedicated capability socket is not part of this baseline import.

The controller now waits for a closed target to disappear from the CDP
target list. A missing-target error is ignored only if the target is
independently confirmed gone. The separate close-target module is copied
with the controller. Other browser actions remain unchanged.

The controller's internal headless regression test launches Chromium,
uses a local delayed HTTP fixture, observes the navigation status banner,
and checks that the two-tab count returns to one when going home. CI uses
a temporary test copy with only the Chromium executable path substituted
for portability, and runs multiple independent fresh profiles. The original source hash
remains recorded above. Physical
Wayland, manual mode, audio/OSK and device focus checks are still separate.

Run with a dedicated test environment and no live Faceboard on port 2525:

```sh
CHROMIUM_PATH=/path/to/chromium node --test tests/chromium-controller.test.mjs
```

The optional dedicated capability socket implements the contract in
common/capabilities/README.md. Only exact registered HTTPS pages may be
read anonymously, after the current visible external tab is checked.
Opening a registered login URL makes the resulting tab ineligible for
public reading. Normal mode offers only public reading from the approved URL explicitly
opened through the external-open helper. It does not expose existing
manual tabs or registered login URLs. The standard browser profile
and new-window handling remain unchanged; an unavailable private pipe
disables public reading. Close, navigation, lack of focus or unknown
loader identity refuses the read. Physical Wayland focus remains to
be verified on the device.

## Reviewed device upgrade

The normal apply still refuses to overwrite a different controller.
For reviewed prior versions only, use the explicit
`--upgrade-reviewed` option after closing a voice call. It checks the
old SHA-256, saves a private copy under faceboard-controller-backup,
installs sibling modules, and swaps the entry point last. It does not
restart Chromium or the kiosk service. Review and restart separately.
If the new controller fails, restore the recorded backup controller and manual-public.mjs (if present)
with mode 0644 and restart the same service; the unused sibling modules
may remain. Unknown existing code or conflicting modules is refused.

Normal-mode registration uses the exact loader returned by Page.navigate.
Initial Wayland focus is not required for registration; focus is required
before and after every read. Fixed MANUAL_PUBLIC_* diagnostics contain no
URLs, tab IDs, credentials, page content or exceptions.

### Normal browser tab focus

In manual (non-kiosk) mode the same fixed `FOCUS_HOME` and
`FOCUS_EXTERNAL` socket commands switch to the existing Faceboard home
tab or the last tab explicitly opened via the controller. The controller
only tracks a newly created target whose URL matches the opening request.
It neither navigates nor closes tabs on focus; unknown or missing tabs
return an error. Tracking for focus never grants public-page reading or
exposes target IDs, URLs, browser contents or credentials to Gemini.

### Numbered tabs (manual mode only)

The optional capability socket can enumerate up to 20 ordinary HTTPS
tabs explicitly opened through Faceboard and identified as a newly created
exact target. It returns only stable tab numbers and hostnames, never target
IDs, full URLs, titles, profile data or page text. Existing manually opened
tabs, local pages, registered tool origins, query/fragment URLs and changed
or closed tabs are not listed. Selecting a number only activates the
known existing tab. Home/external focus and kiosk two-tab behavior are
unchanged. Reading remains restricted to configured exact public pages via
the separate anonymous reader; tab registration is not read authorization.

A reviewed upgrade must install the updated capability helper separately
after reviewing its exact old version; preserve the old helper and
capability-server.mjs for rollback. No automatic restart.

An optional one-shot anonymous site read is distinct from active-tab
reading. In manual mode, with a valid local capability configuration,
a user may explicitly request the root of a public HTTPS site without
adding it to the persistent publicPages list. No paths, queries,
fragments, registered tool origins, private addresses or redirects are
accepted. The temporary scope is reconstructed per request and the
existing anonymous fetch bounds still apply. The controller never
reads the ordinary Chromium DOM or moves its existing tabs for this
operation. No arbitrary link following is implemented.

Manual-mode recovery: the home target is remembered during private-pipe
startup. If multiple exact local Faceboard home tabs exist, the controller
prefers the remembered target or deterministically chooses one existing
home. Opening the home URL focuses that target instead of opening a
duplicate. It does not close any existing tabs.

For new ordinary external pages, the controller creates a fresh CDP page
target, explicitly navigates it and verifies that exact target's URL
before tracking it. No CLI tab-diff guessing and no unrelated manual tab
adoption. Redirected, failed, nonpublic or DNS-unverified targets are not
registered in the numbered tab catalog. Reading authorization remains
separate. The existing fixed home and external focus helpers remain.

Fixed MANUAL_PUBLIC_* codes distinguish pipe readiness, missing home,
focus success/failure, exact target confirmation, URL change, unconfirmed
target, catalog registration, ineligible URL and DNS failure. They
contain no target ID, URL, credentials or page data.

Chromium also starts with `--remote-debugging-port=0` alongside the pipe.
The random loopback DevTools endpoint is discovered by the faceboard
server from the profile's `DevToolsActivePort` file for browser control
(`POST /browser`); no fixed debugging port is exposed.
