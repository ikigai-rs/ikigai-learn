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

#[test]
fn malformed_directives_are_refused_naming_the_unit_and_line() {
    let cases: &[(&str, &str)] = &[
        (
            "# A\n\n<!-- @question kind=short\nprompt: P\n-->",
            "Unit `intro`, line 3: the question has no id: add `id=` with a name of letters, digits, dots, hyphens and underscores.",
        ),
        (
            "<!-- @question id=q kind=essay\nprompt: P\n-->",
            "Unit `intro`, line 1: the question `q` has kind `essay`: use `choice`, `short` or `exercise`.",
        ),
        (
            "<!-- @question id=q kind=choice\nprompt: P\noption a: One\n-->",
            "Unit `intro`, line 1: the choice question `q` has 1 option: give it two or more `option ID:` lines.",
        ),
        (
            "<!-- @question id=q kind=short\n-->",
            "Unit `intro`, line 1: the question `q` has no prompt: add a `prompt:` line saying what it asks.",
        ),
        (
            "x\n<!-- @question id=q kind=short\nprompt: P\nanswer: spaced practice\n-->",
            "Unit `intro`, line 4: the question `q` has a `answer` field, which puts its key in the unit's source: remove it and put the key in the unit's file under the course's sealed path.",
        ),
        (
            "<!-- @key why-test b -->",
            "Unit `intro`, line 1: a `@key` directive puts an answer key in the unit's source, which every renderer reads: remove it and put the key in the unit's file under the course's sealed path.",
        ),
        (
            "<!-- @question id=e kind=exercise\nprompt: P\n-->",
            "Unit `intro`, line 1: the exercise `e` does not state its time: add `minutes=` with the whole minutes it takes.",
        ),
        (
            "<!-- @question id=e kind=exercise minutes=5 check=person\nprompt: P\n-->",
            "Unit `intro`, line 1: the exercise `e` asks for a `person` check, which is reserved and not built yet: use `script` or `self`.",
        ),
        (
            "<!-- @question id=e kind=exercise minutes=0\nprompt: P\n-->",
            "Unit `intro`, line 1: the exercise `e` has minutes `0`: use a whole number of minutes, 1 or more.",
        ),
        (
            "<!-- @question id=q kind=short\nprompt: P\n-->\n<!-- @question id=q kind=short\nprompt: Q\n-->",
            "Unit `intro`, line 4: the question id `q` is already used on line 1: give each question in a unit, and in a page, its own id.",
        ),
        (
            "<!-- @question id=q kind=short\nprompt: P\npredict: R\n-->",
            "Unit `intro`, line 3: the question `q` is a short question, and only an exercise asks for a prediction: remove it, or make it `kind=exercise`.",
        ),
        (
            "<!-- @question id=q kind=short\nwhat is this\n-->",
            "Unit `intro`, line 2: in the question `q`, the line `what is this` is not a field: write `prompt: …`, `option ID: …` or `predict: …`.",
        ),
    ];
    for (text, want) in cases {
        assert_eq!(refusal(text), *want, "{text}");
    }
}

#[test]
fn a_directive_in_fenced_code_is_an_example_not_a_question() {
    let qs = question::parse(
        "u",
        "```\n<!-- @question id=q kind=short\nprompt: P\n-->\n```\n",
    )
    .unwrap();
    assert!(qs.is_empty());
}

#[test]
fn the_card_vectors_hold() {
    let path = PathBuf::from(env!("CARGO_MANIFEST_DIR")).join("../../docs/card-vectors.json");
    let vectors: Vec<serde_json::Value> =
        serde_json::from_str(&std::fs::read_to_string(path).unwrap()).unwrap();
    assert_eq!(vectors.len(), 4);
    for v in vectors {
        let qs = question::parse("u", v["directive"].as_str().unwrap()).unwrap();
        assert_eq!(qs.len(), 1);
        assert_eq!(qs[0].card(), v["card"], "{}", v["name"]);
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
    assert!(
        !e.to_string().contains("interleaving"),
        "the key stays sealed"
    );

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
    for (who, cap) in [
        ("reader", reader()),
        ("learner", learner),
        ("other", other),
        ("file", file_only),
    ] {
        let got = get(&k, KEY, &cap);
        assert!(matches!(got, Err(Error::Denied(_))), "{who}: {got:?}");
    }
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
