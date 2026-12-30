A release built before a chapter unit could list ranges (ledger #5364): the `spacing` unit's
files exactly as `tools/build_release.py` wrote them for `sample/course` at `v1` on main at
c6d90cf (`git show c6d90cf:sample/release/v1/unit/spacing/unit.toml` and so on). Kept byte for
byte, so `tests/course.rs` shows a release from before that change still reads. Do not
rebuild it.
