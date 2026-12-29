# Faceboard Setup

Set up Faceboard on different devices.

- `common/`: shared Faceboard versions and service.
- `devices/surface-go2/`: Surface Go 2 setup and tuning.
- `devices/thinkpad/`: ThinkPad profile (not ready yet).

## Current status

This is the first reviewed setup draft. The Surface Go 2 profile records
tested settings from the device. It is not yet a complete clean-install
recipe. The Chromium controller, Muse SDK pairing, volume/wake and
keyboard build still need individual review and a clean-device test.

Do not add private keys, pairing files, passwords, access tokens, private
IP addresses, or browser profiles to this repository.

## Usage

Preview the configuration without making any changes:

```sh
./setup.sh surface-go2
```

Apply the reviewed files to your own account:

```sh
./setup.sh surface-go2 --apply
```

Existing files are backed up. A clean-machine install is a separate step;
the setup does not remove other browser packages, change SSH, or restart
the OS. Read each device README before applying changes.
