//! Self-paced courses as ikigai resources.
//!
//! The built parts include [`release`], the grant a learner issues over their
//! own record, [`course`], a course release built by Lectern at a git tag, and [`teacher`],
//! a profile and class listing bound to a gonk person. [`class`] models offerings of those
//! releases and composes their catalog under the caller's authority, and [`session`] holds a
//! class's sessions, each occurrence and the class schedule, expanded by the shared `urn:tz:expand`.
//! A course is a list of names, a learner's work is a ledger, review is a tuplespace, and progress is a question the kernel answers, never stored state. Every name
//! lives under [`NAMESPACE`], singular and type first, partitioned by named keys
//! (`urn:iki:learn:unit:name:{u}`, `urn:iki:learn:course:id:{c}:release:id:{r}`). The repository's
//! README holds the planned resource map.
#![forbid(unsafe_code)]

/// The prefix every name in this module starts with.
///
/// ```
/// assert_eq!(ikigai_learn::NAMESPACE, "urn:iki:learn:");
/// assert!("urn:iki:learn:unit:name:intro".starts_with(ikigai_learn::NAMESPACE));
/// ```
pub const NAMESPACE: &str = "urn:iki:learn:";

pub mod class;
pub mod course;
pub mod key;
pub mod question;
pub mod release;
pub mod session;
pub mod teacher;

pub use release::{space, Release, Scope};
