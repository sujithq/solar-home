# Atomic DSMR sample on Home Assistant OS

This manual custom integration, version 1.0.1, targets the reviewed internal
whole-telegram contract implemented by Home Assistant's built-in DSMR
integration. It does not modify the Core image, replace DSMR or open a second
meter connection. It subscribes to the built-in integration's internal,
per-entry `dsmr_telegram_{entry_id}` dispatcher and applies the same validation
as the existing 2026.10.4 container publisher. Import, export, meter time and
optional attributes come from one accepted telegram, not from independently
updated entities.

This is a downstream custom integration, **not an officially supported DSMR
extension point**. Compatibility is therefore based on the exact SHA-256 of the
built-in `homeassistant/components/dsmr/sensor.py`, which is the reviewed
capability fingerprint. The running Core version is recorded in diagnostics
only; it is not an allowlist gate. A new Core version with the same approved
fingerprint can use this integration without an exact-version match. A custom
DSMR override is rejected even if its file content is identical.

## Reviewed compatibility record

| DSMR `sensor.py` SHA-256 | Reviewed Core releases |
| --- | --- |
| `d6a1636d12dcdd35627fde13a12d5bf99e98f0e7f1cb7907c0dee18238973b9b` | 2026.12.0, 2026.12.1, 2026.12.2 |

The values in this table are the releases used for maintainer review, not the
runtime authorization mechanism. The three released files are byte-identical.
Review confirmed that each dispatches the parsed whole telegram synchronously
on `dsmr_telegram_{entry_id}`, sends `None` on disconnect or cancellation,
starts one reader for the DSMR entry and cancels that reader during shutdown or
unload. At the time of this review, 2026.12.2 is the latest 2026.12 patch.

Setup checks `integration.is_built_in` and then the installed file's hash before
reading the subscriber entry, changing the registry or forwarding the sensor
platform. Three outcomes are intentional:

- **Approved source contract:** setup continues, including for a newer Core
  version whose `sensor.py` has an approved hash.
- **Custom DSMR override:** setup fails closed regardless of source content.
- **Unreviewed built-in source:** setup reports the running Core version and
  observed SHA-256, then fails closed. The built-in DSMR integration itself is
  not disabled or replaced.

Do not add an observed hash to bypass this review. For a changed `sensor.py`,
review the dispatcher payload, call ordering, throttling, disconnect behavior,
first-telegram handling, reader lifecycle and registry implications, then
update the compatibility map, tests, documentation and CI release matrix.

The subscriber inherits the built-in reader's security properties. In
particular, reviewed Core 2026.12 releases pass no authentication key for
encrypted DSMR; CRC detects transmission errors but does not authenticate
telegrams. Protect the meter transport and do not treat this sample as proof
against tampering.

The subscriber waits for a new telegram after setup rather than treating a
cached telegram as new. Missing, invalid, stale, future or nonadvancing meter
timestamps, disconnects and DSMR reloads make the sample unavailable. A timer
expires a sample after at most 30 seconds; the session identifier changes when
the subscriber is recreated. DSMR's own update throttling applies to this
subscriber: if its interval approaches the expiry window, the sample can become
unavailable. Do not change the existing option without separately assessing
the effect on HA event load and obtaining approval.

## Preparation and installation

These are instructions for an approved maintenance window, not authorization to
operate the live installation. A Core restart interrupts HA, meter updates and
automations. Keep downstream clients in their normal unavailable/fail-safe
state.

1. Confirm DSMR is the built-in integration and no custom DSMR component
   overrides it. If upgrading from an earlier `dsmr_atomic` release, review the
   compatibility record above and the new package version before changing the
   Core or custom-integration files. Make a protected, complete HA backup and
   verify a recovery path. Record locally which existing DSMR entry is the
   intended meter; do not copy credentials, device details or meter readings
   into this repository.
2. With a trusted HA OS file-management method already available, replace the
   complete `/config/custom_components/dsmr_atomic` directory with the
   reviewed 1.0.1 directory from the same repository revision. Include
   `translations/en.json`, and remove only stale files from that one custom
   integration directory so the installed package exactly matches the reviewed
   tree. Do not copy anything into the Core image. This is a manual
   installation; a HACS release is not currently provided.
3. Check HA configuration, then restart Home Assistant Core. After it returns,
   use **Settings > Devices & services > Add integration** for a first install,
   select **DSMR atomic grid sample**, and choose the existing DSMR entry. If
   version 1.0.1 is replacing an existing configured release, reload or allow
   startup to reinitialize that entry instead of creating another subscriber.
   Do not create another DSMR entry or reader.
4. If the registry contains the old publisher's entity for the exact DSMR
   entry, the integration migrates it to the new platform, preserving its
   entity ID, unique ID and registry settings. A conflicting or already-loaded
   old entity stops setup; investigate rather than deleting registry data.
   Without an old entry, HA creates an entity; confirm its actual ID in the
   registry before configuring clients. A restored registry entry alone is not
   evidence that a publisher is running.
5. In Developer Tools > States, verify `sensor.dsmr_atomic_grid_sample` is
   available after a new telegram and that `sample_sequence` advances,
   `session` remains stable during ordinary telegrams, and `meter_timestamp`
   and `received_at` are current. Confirm `import_w` and `export_w` coexist in
   the same state and consumers reject unavailable or stale states. If the
   entity ID differs, resolve the registry conflict or explicitly configure
   consumers; never assume a similarly named restored entry is live. Avoid
   sharing raw readings or sensitive logs.

No live Pi installation or physical-meter acceptance has been performed by this
repository change. The offline test uses official reviewed Core images with a
synthetic meter transport; it cannot establish a Pi's local configuration,
clock synchronization, meter behavior or dependent-client operation.

## Upgrade and rollback

Before upgrading either Core or this integration, verify a protected backup and
use an approved maintenance window. Core 2026.12.1 and 2026.12.2 carry the same
approved DSMR contract as 2026.12.0, so they do not require a compatibility
bypass. A later Core release also starts the publisher automatically when its
installed `sensor.py` hash is in the reviewed allowlist. Validate the resulting
atomic state and dependent consumers after each package or Core upgrade.

If setup reports **Unreviewed DSMR sensor.py**, retain the running Core version
and observed hash from the error, then obtain a reviewed subscriber release.
That hash is evidence for maintainers, not a change to apply by hand. The
publisher deliberately remains unavailable while the contract is unreviewed;
the built-in DSMR integration continues independently and consumers must fail
safe. A **custom DSMR override** error is a separate failure: restore the
built-in DSMR integration rather than approving the override.

To roll back the subscriber, remove its integration through HA, remove only
`/config/custom_components/dsmr_atomic`, and restart Core during an approved
maintenance window. This stops atomic publication but does not restore the old
publisher. Migration changes the registry platform and config-entry
association, so removing the component alone does not recreate the old
association or publisher. If those must be restored, use the protected
pre-install HA backup and its documented restoration procedure; verify the
result with the meter disconnected from any competing reader. A backup from an
older custom Docker deployment does not itself recreate that custom image on
HA OS. Do not hand-edit `.storage`.

## References and offline verification

- [DSMR integration](https://www.home-assistant.io/integrations/dsmr/)
- [HA Core 2026.12.0 DSMR sensor source](https://github.com/home-assistant/core/blob/2026.12.0/homeassistant/components/dsmr/sensor.py)
- [HA Core 2026.12.1 DSMR sensor source](https://github.com/home-assistant/core/blob/2026.12.1/homeassistant/components/dsmr/sensor.py)
- [HA Core 2026.12.2 DSMR sensor source](https://github.com/home-assistant/core/blob/2026.12.2/homeassistant/components/dsmr/sensor.py)
- [HA Core 2026.12.0 integration loader](https://github.com/home-assistant/core/blob/2026.12.0/homeassistant/loader.py)
- [Custom integrations](https://developers.home-assistant.io/docs/creating_component_index/)
- [Home Assistant backups](https://www.home-assistant.io/common-tasks/os/#backups)
- [Shared sensor contract](entity-mapping.md)

The isolated regression test in `build/homeassistant/test_haos_atomic.py` and
its CI matrix exercise the official 2026.12.0, 2026.12.1 and 2026.12.2 Core
images with no network and a synthetic transport. They cover the loader, config
flow, registry migration, real DSMR callback and reload, compatibility
diagnostics, subscriber rejection, expiry and recovery. The existing
`atomic_sample.py` is packaged twice because the older Docker build has a
separate build context; the regression test checks that the two copies remain
identical.
