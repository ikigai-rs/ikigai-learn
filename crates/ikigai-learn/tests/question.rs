//! Question directives: the parser and its refusals, the lift over a release through a real
//! kernel, the card vectors renderers pin, and sealed keys under the narrow published grants.
//! The release read is a hand-written fixture (`tests/fixtures/question`, said in its README).
use std::path::PathBuf;
use std::sync::Arc;

use futures::executor::block_on;
use ikigai_core::{Capability, Error, Fallback, Iri, Kernel, Request, Verb};
use ikigai_learn::{course, key, question};

fn fixture() -> PathBuf {
    PathBuf::from(env!("CARGO_MANIFEST_DIR")).join("tests/fixtures/question")
}

fn kernel() -> Kernel {
    let space = Fallback::new(vec![
        Arc::new(course::space("release")),
        Arc::new(key::space("sealed")),
        Arc::new(ikigai_fs::cacheable_space(fixture())),
    ]);
    Kernel::new(Arc::new(space))
}

fn reader() -> Capability {
    Capability::root().attenuate(course::reader_grant("release"))
}

fn get(k: &Kernel, iri: &str, cap: &Capability) -> Result<serde_json::Value, Error> {
    let repr = block_on(k.issue(Request::new(Verb::Source, Iri::parse(iri).unwrap()), cap))?;
    Ok(serde_json::from_slice(&repr.bytes).unwrap())
}

fn refusal(text: &str) -> String {
    question::parse("intro", text).unwrap_err().to_string()
}

fn vectors(name: &str) -> serde_json::Value {
    let path = PathBuf::from(env!("CARGO_MANIFEST_DIR"))
        .join("../../docs")
        .join(name);
    serde_json::from_str(&std::fs::read_to_string(path).unwrap()).unwrap()
}

/// `docs/directive-vectors.json` is shared with the builder's parser (tools/directive.py,
/// tested in tools/test_build_release.py), so the two refuse the same directives, word for
/// word.
#[test]
fn malformed_directives_are_refused_naming_the_unit_and_line() {
    let v = vectors("directive-vectors.json");
    let refused = v["refused"].as_array().unwrap();
    assert!(refused.len() >= 30);
    for case in refused {
        let text = case["text"].as_str().unwrap();
        assert_eq!(
            refusal(text),
            case["refusal"].as_str().unwrap(),
            "{}",
            case["name"]
        );
    }
    for case in v["accepted"].as_array().unwrap() {
        let ids: Vec<String> = question::parse("intro", case["text"].as_str().unwrap())
            .unwrap()
            .into_iter()
            .map(|q| q.id)
            .collect();
        assert_eq!(serde_json::json!(ids), case["ids"], "{}", case["name"]);
    }
}

#[test]
fn a_refusal_never_shows_the_text_of_a_line() {
    // The line could hold a key: the refusal names the unit and the line only.
    for text in [
        "<!-- @question id=q kind=short\nthe zebra is the answer\n-->",
        "<!-- @question id=q kind=short\nzebra says: the answer\n-->",
        "<!-- @question id=q kind=choice\nprompt: P\noption a (zebra): One\noption b: Two\n-->",
    ] {
        let got = refusal(text);
        assert!(!got.contains("zebra"), "{got}");
    }
}

#[test]
fn a_built_page_has_no_fences() {
    // mdBook turns a fenced example into escaped code, so a fence line in a page's HTML is
    // text: it never hides a later question.
    let page = "<pre><code>x\n```\n</code></pre>\n<!-- @question id=q kind=short\nprompt: P\n-->\n";
    assert_eq!(question::parse_page("u", page).unwrap().len(), 1);
    assert_eq!(question::parse("u", page).unwrap().len(), 0);
}

/// `docs/card-vectors.json`: what a renderer's card shows, which both plugin items pin. A
/// card's text is plain; a renderer escapes it.
#[test]
fn the_card_vectors_hold() {
    let vectors = vectors("card-vectors.json");
    let vectors = vectors.as_array().unwrap();
    assert_eq!(vectors.len(), 13);
    for v in vectors {
        let text = v["directive"].as_str().unwrap();
        if let Some(want) = v.get("refusal") {
            assert_eq!(
                question::parse("u", text).unwrap_err().to_string(),
                want.as_str().unwrap(),
                "{}",
                v["name"]
            );
            continue;
        }
        let qs = question::parse("u", text).unwrap();
        if v["card"].is_null() {
            assert!(qs.is_empty(), "{}", v["name"]);
            continue;
        }
        assert_eq!(qs.len(), 1);
        assert_eq!(qs[0].card(), v["card"], "{}", v["name"]);
        let card = qs[0].card();
        assert!(
            card.get("answer").is_none() && card.get("key").is_none(),
            "{}",
            v["name"]
        );
    }
}

#[test]
fn a_deck_question_lifts_with_its_slide() {
    let k = kernel();
    let q = get(
        &k,
        "urn:iki:learn:question:unit:name:deck:release:id:v1:id:why-test",
        &reader(),
    )
    .unwrap();
    assert_eq!(q["kind"], "choice");
    assert_eq!(q["prompt"], "Which helps you remember more a week later?");
    assert_eq!(
        q["options"][1],
        serde_json::json!({"id": "b", "text": "Testing yourself on it"})
    );
    assert_eq!(q["provenance"]["file"], "slides/01-why.md");
    assert_eq!(q["provenance"]["sourceSlide"], 2);
    assert_eq!(
        q["provenance"]["slide"],
        "urn:iki:learn:slide:unit:name:deck:release:id:v1:number:2"
    );
    assert!(
        !q.to_string().contains("\"answer\""),
        "a question never carries its key"
    );

    let e = get(
        &k,
        "urn:iki:learn:question:unit:name:deck:release:id:v1:id:recall-three",
        &reader(),
    )
    .unwrap();
    assert_eq!(e["minutes"], 5);
    assert_eq!(e["countsTowardUnitTime"], false);
    assert_eq!(e["checks"], serde_json::json!(["script", "self"]));
    assert_eq!(e["key"]["selfCheckOpens"], "after-hand-in");
    assert_eq!(e["provenance"]["file"], "slides/02-practice.md");
    assert!(!e.to_string().contains("zebra"), "the key stays sealed");

    let unit = get(&k, "urn:iki:learn:unit:name:deck:release:id:v1", &reader()).unwrap();
    assert_eq!(
        unit["questions"],
        serde_json::json!([
            "urn:iki:learn:question:unit:name:deck:release:id:v1:id:why-test",
            "urn:iki:learn:question:unit:name:deck:release:id:v1:id:recall-three",
        ])
    );
    let fenced = get(
        &k,
        "urn:iki:learn:question:unit:name:deck:release:id:v1:id:inside-a-fence",
        &reader(),
    );
    assert!(matches!(fenced, Err(Error::NotFound(_))), "{fenced:?}");
}

#[test]
fn a_chapter_question_belongs_to_the_range_that_holds_it() {
    let k = kernel();
    let q = get(
        &k,
        "urn:iki:learn:question:unit:name:chapter:release:id:v1:id:plan-week",
        &reader(),
    )
    .unwrap();
    assert_eq!(q["provenance"]["file"], "practice/retrieval.md");
    assert_eq!(
        q["provenance"]["section"],
        "urn:iki:learn:section:unit:name:chapter:release:id:v1:anchor:name:a-schedule"
    );
    let unit = get(
        &k,
        "urn:iki:learn:unit:name:chapter:release:id:v1",
        &reader(),
    )
    .unwrap();
    assert_eq!(unit["questions"].as_array().unwrap().len(), 2);
    let outside = get(
        &k,
        "urn:iki:learn:question:unit:name:chapter:release:id:v1:id:outside-main",
        &reader(),
    );
    assert!(matches!(outside, Err(Error::NotFound(_))), "{outside:?}");
}

/// A unit of several pages: a question on a later page is the unit's, and names that page's
/// chapter and section.
#[test]
fn a_question_on_a_later_page_is_the_units() {
    let k = kernel();
    let unit = "urn:iki:learn:unit:name:pages:release:id:v1";
    let id = "urn:iki:learn:question:unit:name:pages:release:id:v1:id:define-spacing";
    assert_eq!(
        get(&k, unit, &reader()).unwrap()["questions"],
        serde_json::json!([id])
    );
    let q = get(&k, id, &reader()).unwrap();
    assert_eq!(q["provenance"]["file"], "practice/retrieval.md");
    assert_eq!(
        q["provenance"]["section"],
        "urn:iki:learn:section:unit:name:pages:release:id:v1:anchor:name:spacing-it-out"
    );
}

const KEY: &str =
    "urn:iki:learn:key:course:id:sample:release:id:v1:unit:name:deck:question:id:why-test";

#[test]
fn a_key_answers_only_under_its_course_key_capability() {
    let k = kernel();
    let holder = Capability::root().attenuate(key::holder_grant("sealed", "sample"));
    let got = get(&k, KEY, &holder).unwrap();
    assert_eq!(got["answer"], "b");
    assert_eq!(
        got["question"],
        "urn:iki:learn:question:unit:name:deck:release:id:v1:id:why-test"
    );

    // Every other caller is Denied: a course reader, a learner sharing their record, another
    // course's key holder, and a holder of the raw file scope alone.
    let learner =
        Capability::root().attenuate(ikigai_learn::release::learner_grant("n1", "urn:p:l"));
    let other = Capability::root().attenuate(key::holder_grant("sealed", "other"));
    let file_only = Capability::root().attenuate([key::fs_read("sealed", "sample")]);
    // Another course's key capability with this course's file scope: the kernel's floor
    // admits it (the door declares the key family), so only the door's own check of this
    // course's key capability denies it.
    let mixed =
        Capability::root().attenuate([key::scope("other"), key::fs_read("sealed", "sample")]);
    for (who, cap) in [
        ("reader", reader()),
        ("learner", learner),
        ("other", other),
        ("file", file_only),
        ("mixed", mixed),
    ] {
        let got = get(&k, KEY, &cap);
        assert!(matches!(got, Err(Error::Denied(_))), "{who}: {got:?}");
    }
    // The door declares the key family, so the kernel's floor denies a caller who holds no
    // course's key capability before the door runs.
    let declared = k
        .describe(&Iri::parse(KEY).unwrap())
        .expect("the key door describes itself")
        .required_scopes(Verb::Source);
    assert!(
        declared.iter().any(|s| s == key::KEY_FAMILY),
        "{declared:?}"
    );
    // A course reader cannot read the sealed file around the door either.
    let raw = block_on(k.issue(
        Request::new(
            Verb::Source,
            Iri::parse("urn:file:sealed/sample/v1/deck.toml").unwrap(),
        ),
        &reader(),
    ));
    assert!(matches!(raw, Err(Error::Denied(_))), "{raw:?}");
}

#[test]
fn a_question_is_cacheable_and_a_key_never_is() {
    let k = kernel();
    let q = Request::new(
        Verb::Source,
        Iri::parse("urn:iki:learn:question:unit:name:deck:release:id:v1:id:why-test").unwrap(),
    );
    block_on(k.issue(q.clone(), &reader())).unwrap();
    assert!(k.is_cached(&q, &reader()), "a question caches for good");

    let holder = Capability::root().attenuate(key::holder_grant("sealed", "sample"));
    let request = Request::new(Verb::Source, Iri::parse(KEY).unwrap());
    block_on(k.issue(request.clone(), &holder)).unwrap();
    assert!(!k.is_cached(&request, &holder), "no cache holds a key");
}

#[test]
fn a_malformed_key_file_is_refused_by_its_line_only() {
    let k = kernel();
    let holder = Capability::root().attenuate(key::holder_grant("sealed", "sample"));
    let got = get(
        &k,
        "urn:iki:learn:key:course:id:sample:release:id:v1:unit:name:broken:question:id:why-test",
        &holder,
    );
    let Err(Error::Endpoint(message)) = got else {
        panic!("{got:?}")
    };
    assert_eq!(
        message,
        "the key file of unit `broken` is malformed at line 2: correct that line"
    );
    assert!(!message.contains("zebra"));
}

/// The key file is read under the course's file scope alone, never the caller's whole
/// capability: a spy in front of the file space records what the read arrives with.
#[test]
fn the_key_file_is_read_under_the_narrowed_scope_only() {
    use ikigai_core::{AsyncFnEndpoint, EndpointSpace, ReprType, Representation, UriTemplate};
    use std::sync::Mutex;
    let seen: Arc<Mutex<Vec<(bool, bool)>>> = Arc::default();
    let record = seen.clone();
    let spy = AsyncFnEndpoint::new("spy", move |inv| {
        let record = record.clone();
        Box::pin(async move {
            record.lock().unwrap().push((
                inv.capability.allows(&key::scope("sample")),
                inv.capability.allows("urn:cap:example:other"),
            ));
            Ok(Representation::new(
                ReprType::new("application/toml"),
                b"[question.why-test]\nanswer = \"b\"\n".to_vec(),
            ))
        })
    });
    let space = Fallback::new(vec![
        Arc::new(key::space("spy")),
        Arc::new(EndpointSpace::new().bind(
            UriTemplate::parse("urn:file:spy/sample/v1/{f}").unwrap(),
            spy,
        )),
    ]);
    let k = Kernel::new(Arc::new(space));
    let mut grant = key::holder_grant("spy", "sample");
    grant.push("urn:cap:example:other".into());
    let holder = Capability::root().attenuate(grant);
    let got = get(
        &k,
        "urn:iki:learn:key:course:id:sample:release:id:v1:unit:name:deck:question:id:why-test",
        &holder,
    )
    .unwrap();
    assert_eq!(got["answer"], "b");
    assert_eq!(*seen.lock().unwrap(), [(false, false)]);
}
