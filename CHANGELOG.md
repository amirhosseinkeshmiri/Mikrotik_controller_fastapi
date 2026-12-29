# Changelog

## 2.0.0-rc.1 · Native V2 Phase 06

- Restricted diagnostic exports to new JSON files, invalidated stale adapter selections and bounded identity rechecks.
- Preserved column widths, reduced the initial user view to eight selectable columns and expanded bilingual offline help.
- Serialized application writes through commit, pinned the verified SQLite 3.55.0 Windows runtime and added a cross-runner encrypted restore check.
- Built a per-user NSIS installer with installed-app smoke, migration and preservation checks. No schema, accounting or retention changes.
- Physical Windows and RouterOS acceptance is pending. See [release notes](native/RELEASE_NOTES.fa.md).

## Native V2 · Phase 05

- Added offline Gregorian and Jalali usage reports with range coverage, searchable account generations, CSV and XLSX.
- Added portable SQLite snapshots, optional password encryption, verified automatic rotation, recovery after interruption and maintenance.
- Migrated to schema 4 with shared interval period keys. Retained raw samples and boundaries. See [measurements](native/PHASE05.fa.md).

## Native V2 · Phase 04

- Added persistent per-account counter epochs, observed byte deltas, UTC checkpoints, separate Gregorian and Persian period totals and coverage indicators.
- Added transactional journal boundaries, schema 3 migration snapshots and TLS identity continuity checks.
- Added local timezone and calendar settings. No reporting, export or user-facing backup tools are included.

## Native V2 · Phase 03

- Added confirmed HotSpot account changes, session removal, quotas, cumulative uptime and dedicated profile copies.
- Added SQLite schema 2 with pre-write snapshots and a guard against replaying unresolved resets.
- Windows and Linux automated tests use local HTTPS fixtures. Physical RouterOS validation remains deferred to Phase 06.

## 0.3.0-alpha.1

- Persian-first Windows desktop, offline Vazirmatn, English switching and calendar selection.
- Guided read-only RouterOS setup, isolated simulator, local backup and troubleshooting.
- Refresh adapter CIDRs on demand, capture UDP errors and retain last-seen timestamps.
- Existing app ID and demo data folder retained. Physical router discovery, UAC, actual upgrade from 0.1.0 and removal require operator acceptance. Unsigned candidate.
