//! Sealed answer keys: readable only under a course's key capability.
//!
//! A course keeps its keys in its repository under `sealed/keys/`, one TOML file per unit
//! (`sealed/keys/{u}.toml`), outside every path a renderer reads: never in a deck, a chapter
//! or a published release. The builder refuses a unit whose path holds `sealed/`, and a unit
//! source that carries a key ([`crate::question`]). A host mounts each course's `sealed/keys/`
//! at its release tag as `urn:file:{sealed}/{c}/{r}/`, on a store no course reader holds.
//!
//! ```toml
//! [question.why-test]
//! answer = "b"
//! ```
//!
//! | Name | File read | Answer |
//! |---|---|---|
//! | `urn:iki:learn:key:course:id:{c}:release:id:{r}:unit:name:{u}:question:id:{q}` | `{c}/{r}/{u}.toml` | JSON: the key. Denied without [`scope`]`(c)` |
//!
//! The door checks [`scope`]`(c)` on every call and reads the key file narrowed to
//! `urn:cap:fs:read:{sealed}/{c}`, so one course's key capability never reads another's keys.
//! Its answer is never marked cacheable, so no shared cache holds a key for the next caller.
//! Opening one key to one learner after a hand-in (a `self` check) is a later item; nothing
//! here opens a key to a learner or makes a course's keys readable by its readers.
use ikigai_core::{
    ArgSpec, AsyncFnEndpoint, Description, EndpointSpace, Error, FailureClass, Iri, ReprType,
    Representation, UriTemplate, Verb,
};
use serde::Deserialize;
use serde_json::json;
use std::collections::BTreeMap;

/// One sealed key.
pub const KEY_TEMPLATE: &str =
    "urn:iki:learn:key:course:id:{c}:release:id:{r}:unit:name:{u}:question:id:{q}";

/// Every course's key capability, as this door declares it: a caller holds one course's.
pub const KEY_FAMILY: &str = "urn:cap:learn:key:read:course:id:*";

/// The path in a course repository that holds its keys, one `{u}.toml` per unit.
pub const SEALED_PATH: &str = "sealed/keys";

/// The capability that reads course `c`'s keys, in the ecosystem's `urn:cap:learn:` spelling
/// the 0.2.0 rename kept.
///
/// ```
/// assert_eq!(ikigai_learn::key::scope("sample"), "urn:cap:learn:key:read:course:id:sample");
/// ```
pub fn scope(c: &str) -> String {
    format!("urn:cap:learn:key:read:course:id:{c}")
}

/// The file scope over one course's keys under `urn:file:{sealed}/`.
pub fn fs_read(sealed: &str, c: &str) -> String {
    format!("urn:cap:fs:read:{}/{c}", sealed.trim_end_matches('/'))
}

/// The published grant of a key holder for course `c`: [`scope`]`(c)` and [`fs_read`] over
/// that course's keys, nothing else. Never minted for a learner or a learner's agent.
pub fn holder_grant(sealed: &str, c: &str) -> Vec<String> {
    vec![scope(c), fs_read(sealed, c)]
}

#[derive(Deserialize)]
struct KeyFile {
    #[serde(default)]
    question: BTreeMap<String, Entry>,
}

#[derive(Deserialize)]
struct Entry {
    answer: toml::Value,
}

/// The key space, reading keys under `urn:file:{sealed}/`.
pub fn space(sealed: &str) -> EndpointSpace {
    let sealed = sealed.trim_end_matches('/').to_string();
    let mut d = Description::new("learn-key")
        .title("A sealed answer key")
        .summary(
            "JSON: the key of one question of a unit at a release. Denied without the course's \
             key capability, urn:cap:learn:key:read:course:id:{c}.",
        )
        .verb(Verb::Source)
        .verb(Verb::Meta)
        .requires(KEY_FAMILY)
        .requires(format!("urn:cap:fs:read:{sealed}/*"))
        .fails(FailureClass::Permanent)
        .fails(FailureClass::Unknown)
        .output("application/json");
    for (n, s) in [
        ("c", "the course's name"),
        ("r", "the release: a git tag"),
        ("u", "the unit's name"),
        ("q", "the question's id"),
    ] {
        d = d.input(
            ArgSpec::new(n)
                .summary(s)
                .class("http://www.w3.org/2001/XMLSchema#string")
                .binding(),
        );
    }
    let endpoint = AsyncFnEndpoint::new("learn-key", move |inv| {
        let sealed = sealed.clone();
        Box::pin(async move {
            let key = crate::course::key;
            let c = key(inv, "c")?;
            if !inv.capability.allows(&scope(c)) {
                return Err(Error::Denied(
                    format!(
                        "an answer key of course `{c}` is sealed: it is read only under {}",
                        scope(c)
                    )
                    .into(),
                ));
            }
            let (r, u, q) = (key(inv, "r")?, key(inv, "u")?, key(inv, "q")?);
            let iri = Iri::parse(format!("urn:file:{sealed}/{c}/{r}/{u}.toml"))
                .map_err(|e| Error::Endpoint(format!("a key path is not an IRI: {e}")))?;
            let repr = inv
                .source_attenuated(&iri, [fs_read(&sealed, c)])
                .await
                .map_err(|e| match e {
                    Error::NotFound(_) => Error::NotFound(format!(
                        "unit `{u}` of course `{c}` at release `{r}` has no keys"
                    )),
                    other => other,
                })?;
            let text = String::from_utf8(repr.bytes)
                .map_err(|_| Error::Endpoint(format!("the key file of unit `{u}` is not UTF-8")))?;
            // The refusal names the line only: the parser's own message quotes the file,
            // and the file is keys.
            let file: KeyFile = toml::from_str(&text).map_err(|e| {
                let line = e
                    .span()
                    .map(|s| 1 + text[..s.start.min(text.len())].matches('\n').count());
                Error::Endpoint(match line {
                    Some(n) => format!(
                        "the key file of unit `{u}` is malformed at line {n}: correct that line"
                    ),
                    None => format!("the key file of unit `{u}` is malformed: correct it"),
                })
            })?;
            let entry = file.question.get(q).ok_or_else(|| {
                Error::NotFound(format!("unit `{u}` has no key for the question `{q}`"))
            })?;
            let answer = serde_json::to_value(&entry.answer)
                .map_err(|e| Error::Endpoint(format!("a key is not JSON: {e}")))?;
            let body = json!({
                "@id": format!(
                    "urn:iki:learn:key:course:id:{c}:release:id:{r}:unit:name:{u}:question:id:{q}"
                ),
                "question": crate::question::question_iri(u, r, q),
                "answer": answer,
            });
            // Never cacheable: a key must not outlive the caller who could read it.
            Ok(Representation::new(
                ReprType::new("application/json"),
                body.to_string().into_bytes(),
            ))
        })
    })
    .with_description(d);
    EndpointSpace::new().bind(
        UriTemplate::parse(KEY_TEMPLATE).expect("the template is valid"),
        endpoint,
    )
}
