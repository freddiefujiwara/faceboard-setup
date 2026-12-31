# Surface Chromium controller

This is the unchanged controller from the working Surface device.
Its reviewed SHA-256 is:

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

The controller's internal headless regression test launches Chromium,
uses a local delayed HTTP fixture, observes the navigation status banner,
and checks that the two-tab count returns to one when going home. CI uses
a temporary test copy with only the Chromium executable path substituted
for portability, and verifies the original file hash first. Physical
Wayland, manual mode, audio/OSK and device focus checks are still separate.

Run with a dedicated test environment and no live Faceboard on port 2525:

```sh
CHROMIUM_PATH=/path/to/chromium node --test tests/chromium-controller.test.mjs
```
