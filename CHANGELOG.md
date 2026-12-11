# Changelog

## 0.2.2 (unreleased)

- Add class offerings with per-class permissions, persistent pages, course and teacher
  listings, and a clock-aware catalog. Hosts opt in with the class space and its storage
  grants. Existing course, release, and teacher files do not change.
- Delegate class storage on the class directory rather than one file per ID, so
  `urn:kernel:catalog` (which lists delegation scopes since ikigai-vocab 0.5.5) names no class.
  `class::grants()` takes no IDs. The class file locations do not change.
- Build for wasm32 again on a fresh resolve.

## 0.2.1

- Add gonk-bound teacher profiles, a class-listing HTML page, and the persistent teacher IRI
  alias. Hosts opt in by provisioning teacher IDs and installing the teacher space and grants.

## 0.2.0

- Change resource names and vocabulary to `urn:iki:learn:` with keyed partitions. The built
  0.1.0 resource names remain deprecated aliases through this release, scheduled for removal in
  0.3.0. Existing `urn:cap:learn:` capabilities retain the ecosystem spelling.
- Read 0.1.0 release and enrollment atoms and manifest formats. Migrate persisted release atoms
  with a backup and atomic conditional replacement; hosts run the migration before serving an
  upgraded state root. See the README for upgrade details and the planned certificate resources.
