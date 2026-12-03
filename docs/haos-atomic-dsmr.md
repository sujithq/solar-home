# Atomic DSMR sample on Home Assistant OS

This manual custom integration targets **Home Assistant Core 2026.12.0** on
Home Assistant OS, including Raspberry Pi 5. It does not modify the Core image,
replace DSMR, or open a second meter connection. It subscribes to the built-in
DSMR integration's internal, per-entry whole-telegram dispatcher and applies the
same validation as the existing 2026.10.4 container publisher. Import, export,
meter time and optional attributes come from one accepted telegram, not from
independently updated entities.

This is a downstream custom integration, **not an officially supported DSMR
extension point**. Core 2026.12.0 dispatches the parsed telegram synchronously
before storing it; the signal is an internal implementation detail. Updates,
including patch releases, may change it. The subscriber checks both the exact
Core version and SHA-256 of the built-in DSMR sensor source and refuses to start
for an unreviewed version or a custom DSMR override. This protects the sample;
it does not disable or replace the existing DSMR integration.
The subscriber inherits the built-in reader's security properties. In
particular, Core 2026.12.0 passes no authentication key for encrypted DSMR;
CRC detects transmission errors but does not authenticate telegrams. Protect
the meter transport and do not treat this sample as proof against tampering.

The subscriber waits for a new telegram after setup rather than treating a cached
telegram as new. Missing, invalid, stale, future or nonadvancing meter timestamps,
disconnects and DSMR reloads make the sample unavailable. A timer expires a
sample after at most 30 seconds; the session identifier changes when the
subscriber is recreated. DSMR's own update throttling applies to this subscriber:
if its interval approaches the expiry window, the sample can become unavailable.
Do not change the existing option without separately assessing the effect on HA
event load and getting approval.

## Preparation and installation

These are instructions for an approved maintenance window, not authorization to
operate the live installation. A Core restart interrupts HA, meter updates and
automations. Keep downstream clients in their normal unavailable/fail-safe state.

1. Confirm the running Core is exactly 2026.12.0 and DSMR is the built-in
   integration. Make a protected, complete HA backup and verify a recovery
   path. Record locally which existing DSMR entry is the intended meter; do not
   copy credentials, device details or meter readings into this repository.
2. With a trusted HA OS file-management method already available, copy the
   entire `custom_components/dsmr_atomic` directory from the same reviewed
   repository revision to `/config/custom_components/dsmr_atomic`. Include
   `translations/en.json`; do not overwrite an existing directory without
   reviewing it first. Do not copy anything into the Core image. This is a
   manual installation; a HACS release is not currently provided.
3. Check HA configuration, then restart Home Assistant Core. After it returns,
   use **Settings > Devices & services > Add integration**, select **DSMR
   atomic grid sample**, and choose the existing DSMR entry. Do not create
   another DSMR entry or reader.
4. If the registry contains the old publisher's entity for this exact DSMR
   entry, the integration migrates it to the new platform, preserving its entity
   ID, unique ID and registry settings. A conflicting or already-loaded old
   entity stops setup; investigate rather than deleting registry data. Without
   an old entry, HA creates an entity; confirm its actual ID in the registry
   before configuring clients. A restored registry entry alone is not evidence
   that a publisher is running.
5. In Developer Tools > States, verify `sensor.dsmr_atomic_grid_sample` is
   available after a new telegram and that its `sample_sequence` advances,
   `session` remains stable during ordinary telegrams, and `meter_timestamp`
   and `received_at` are current. Confirm `import_w` and `export_w` coexist in
   the same state and consumers reject unavailable/stale states. If the entity
   ID differs, resolve the registry conflict or explicitly configure consumers;
   never assume a similarly named restored entry is live. Avoid sharing raw
   readings or sensitive logs.

No live Pi installation or physical-meter acceptance has been performed by this
repository change. The offline test uses the real Core 2026.12.0 image with a
synthetic meter transport; it cannot establish the Pi's local configuration,
clock synchronization, meter behavior or dependent client operation.

## Upgrade and rollback

Before upgrading Core, verify a protected backup and obtain a newly reviewed
subscriber version for the **exact** Core release. Review its DSMR dispatcher,
parser validation, lifecycle, entity registry migration and checksum, then test
with synthetic telegrams and reconnects. If no compatible version is available,
the publisher deliberately remains unavailable after the upgrade; consumers
must fail safe. The built-in DSMR integration continues independently. Do not
simply change the version or hash to bypass review.

To roll back the subscriber, remove its integration through HA, remove only its
`/config/custom_components/dsmr_atomic` directory, and restart Core during an
approved maintenance window. This stops atomic publication but does not restore
the old publisher. Migration changes the registry platform and config-entry
association, so removing the component alone does not recreate the old
association or publisher. If those must be restored, use the protected
pre-install HA backup and its documented restoration procedure; verify the
result with the meter disconnected from any competing reader. A backup from an
older custom Docker deployment does not itself recreate that custom image on
HA OS. Do not hand-edit `.storage`.

## References and offline verification

- [DSMR integration](https://www.home-assistant.io/integrations/dsmr/)
- [HA Core 2026.12.0 DSMR sensor source](https://github.com/home-assistant/core/blob/2026.12.0/homeassistant/components/dsmr/sensor.py)
- [HA Core 2026.12.0 integration loader](https://github.com/home-assistant/core/blob/2026.12.0/homeassistant/loader.py)
- [Custom integrations](https://developers.home-assistant.io/docs/creating_component_index/)
- [Home Assistant backups](https://www.home-assistant.io/common-tasks/os/#backups)
- [Shared sensor contract](entity-mapping.md)

The isolated regression test in `build/homeassistant/test_haos_atomic.py` uses the
official 2026.12.0 Core image, no network and a synthetic transport. It exercises
Core's loader, config flow, registry migration, real DSMR callback and reload,
and subscriber rejection, expiry and recovery. The existing `atomic_sample.py`
is packaged twice because the older Docker build has a separate build context;
the regression test checks that the two copies remain identical.
