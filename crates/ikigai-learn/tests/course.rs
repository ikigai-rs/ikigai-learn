//! Every stage W1 name, read through a real kernel over the sample release in
//! `sample/release` (what `tools/build_release.py` writes for `sample/course` at `v1` with
//! the pinned Lectern; the release job rebuilds it and fails if a byte differs, and today
//! refuses it for its CDN load, as the README says), under the published grant
//! [`course::reader_grant`].
use std::path::PathBuf;
use std::sync::Arc;

use futures::executor::block_on;
use ikigai_core::{Capability, Error, Fallback, Iri, Kernel, Request, Verb};
use ikigai_learn::course::{self, CAP_COURSE_READ};

fn kernel() -> Kernel {
    let root = PathBuf::from(env!("CARGO_MANIFEST_DIR")).join("../../sample");
    let space = Fallback::new(vec![
        Arc::new(course::space("release")),
        Arc::new(ikigai_fs::cacheable_space(root)),
    ]);
    Kernel::new(Arc::new(space))
}

/// The published grant, exactly.
fn reader() -> Capability {
    Capability::root().attenuate(course::reader_grant("release"))
}

fn get(kernel: &Kernel, iri: &str, cap: &Capability) -> Result<(String, String), Error> {
    let request = Request::new(Verb::Source, Iri::parse(iri).unwrap());
    let repr = block_on(kernel.issue(request, cap))?;
    Ok((
        repr.repr_type.to_string(),
        String::from_utf8(repr.bytes).unwrap(),
    ))
}

fn json(kernel: &Kernel, iri: &str) -> serde_json::Value {
    let (_, body) = get(kernel, iri, &reader()).unwrap_or_else(|e| panic!("{iri}: {e}"));
    serde_json::from_str(&body).unwrap()
}

#[test]
fn a_release_resolves_from_its_tag_to_its_slides() {
    let k = kernel();
    let course = json(&k, "urn:iki:learn:course:id:sample:release:id:v1");
    assert_eq!(course["release"], "v1");
    let modules = course["modules"].as_array().unwrap();
    assert_eq!(modules.len(), 3);
    assert_eq!(
        modules[0]["units"][0],
        "urn:iki:learn:unit:name:intro:release:id:v1"
    );
    assert_eq!(
        modules[1]["units"][0],
        "urn:iki:learn:unit:name:recall:release:id:v1"
    );

    let unit = json(&k, "urn:iki:learn:unit:name:intro:release:id:v1");
    assert_eq!(unit["kind"], "lectern-deck");
    assert_eq!(unit["lectern"], "ffde44f2bbbca4b7b8f65051a6ef278c1beee918");
    assert_eq!(unit["slides"].as_array().unwrap().len(), 3);

    let (media, html) = get(&k, unit["forms"]["slides"].as_str().unwrap(), &reader()).unwrap();
    assert!(media.starts_with("text/html"), "{media}");
    assert!(html.contains("Welcome"));
    // Self-contained: reveal.js is vendored into the release, loaded from `assets/` only.
    assert!(
        !html.contains("cdn.jsdelivr.net"),
        "the slides load from a CDN"
    );
    assert!(
        html.contains("src=\"assets/reveal-"),
        "the slides do not load the vendored reveal.js"
    );
    let (media, outline) = get(
        &k,
        "urn:iki:learn:unit:name:intro:release:id:v1:form:name:outline",
        &reader(),
    )
    .unwrap();
    assert!(media.starts_with("text/markdown"), "{media}");
    assert!(outline.contains("# Welcome"));
    let (_, transcript) = get(
        &k,
        "urn:iki:learn:unit:name:intro:release:id:v1:form:name:transcript",
        &reader(),
    )
    .unwrap();
    assert_eq!(transcript, outline);
}

#[test]
fn each_slide_names_its_source_file_and_number() {
    let k = kernel();
    let expect = [
        ("intro", 1, "slides/01-welcome.md", 1),
        ("intro", 2, "slides/02-plan.md", 1),
        ("intro", 3, "slides/02-plan.md", 2),
        ("recall", 1, "slides/01-why.md", 1),
        // The partial included by range `#2-3`: its slides keep their own numbers.
        ("recall", 2, "_partials/techniques.md", 2),
        ("recall", 3, "_partials/techniques.md", 3),
    ];
    for (u, n, file, at) in expect {
        let slide = json(
            &k,
            &format!("urn:iki:learn:slide:unit:name:{u}:release:id:v1:number:{n}"),
        );
        assert_eq!(slide["source"], file, "{u} {n}");
        assert_eq!(slide["sourceSlide"], at, "{u} {n}");
        assert_eq!(
            slide["html"],
            format!(
                "urn:iki:learn:unit:name:{u}:release:id:v1:form:name:slides#/{}",
                n - 1
            )
        );
    }
}

#[test]
fn the_answers_are_cacheable() {
    let k = kernel();
    for iri in [
        "urn:iki:learn:course:id:sample:release:id:v1",
        "urn:iki:learn:unit:name:recall:release:id:v1",
        "urn:iki:learn:unit:name:recall:release:id:v1:form:name:slides",
        "urn:iki:learn:slide:unit:name:recall:release:id:v1:number:2",
    ] {
        get(&k, iri, &reader()).unwrap();
        let request = Request::new(Verb::Source, Iri::parse(iri).unwrap());
        assert!(k.is_cached(&request, &reader()), "{iri}");
    }
}

#[test]
fn the_caller_needs_both_scopes_the_doors_declare() {
    let k = kernel();
    let iris = [
        "urn:iki:learn:course:id:sample:release:id:v1",
        "urn:iki:learn:unit:name:intro:release:id:v1",
        "urn:iki:learn:unit:name:intro:release:id:v1:form:name:slides",
        "urn:iki:learn:slide:unit:name:intro:release:id:v1:number:1",
    ];
    let none = Capability::root().attenuate(["urn:cap:other"]);
    // The course read alone, without the file read on the store: refused.
    let course_only = Capability::root().attenuate([CAP_COURSE_READ]);
    // The file read alone does not read the names either.
    let files_only = Capability::root().attenuate([course::fs_read("release")]);
    // The sharing capability of a learner's record is not a course reader.
    let sharing = Capability::root().attenuate([
        ikigai_learn::release::CAP_RELEASE_READ.to_string(),
        course::fs_read("release"),
    ]);
    for iri in iris {
        for (who, cap) in [
            ("none", &none),
            ("course only", &course_only),
            ("files only", &files_only),
            ("sharing", &sharing),
        ] {
            assert!(
                matches!(get(&k, iri, cap), Err(Error::Denied(_))),
                "{who} read {iri}"
            );
        }
        // The published grant works.
        get(&k, iri, &reader()).unwrap_or_else(|e| panic!("{iri}: {e}"));
    }
}

#[test]
fn unknown_names_are_not_found_and_bad_keys_are_refused() {
    let k = kernel();
    for iri in [
        "urn:iki:learn:course:id:nope:release:id:v1",
        "urn:iki:learn:unit:name:intro:release:id:v9",
        "urn:iki:learn:slide:unit:name:intro:release:id:v1:number:4",
        "urn:iki:learn:unit:name:intro:release:id:v1:form:name:handout",
    ] {
        assert!(
            matches!(get(&k, iri, &reader()), Err(Error::NotFound(_))),
            "{iri}"
        );
    }
    for iri in [
        "urn:iki:learn:slide:unit:name:intro:release:id:v1:number:0",
        "urn:iki:learn:slide:unit:name:intro:release:id:v1:number:01",
        "urn:iki:learn:unit:name:..:release:id:v1",
    ] {
        assert!(
            matches!(get(&k, iri, &reader()), Err(Error::InvalidArgument { .. })),
            "{iri}"
        );
    }
}

#[test]
fn canonical_namespace_is_iki_learn() {
    assert_eq!(ikigai_learn::NAMESPACE, "urn:iki:learn:");
}

#[test]
fn old_course_names_are_aliases_with_the_same_bytes() {
    let k = kernel();
    for (old, new) in [
        (
            "urn:learn:course:name:sample:release:v1",
            "urn:iki:learn:course:id:sample:release:id:v1",
        ),
        (
            "urn:learn:unit:name:intro:release:v1",
            "urn:iki:learn:unit:name:intro:release:id:v1",
        ),
        (
            "urn:learn:unit:name:intro:release:v1:form:slides",
            "urn:iki:learn:unit:name:intro:release:id:v1:form:name:slides",
        ),
        (
            "urn:learn:unit:name:intro:release:v1:form:outline",
            "urn:iki:learn:unit:name:intro:release:id:v1:form:name:outline",
        ),
        (
            "urn:learn:unit:name:intro:release:v1:form:transcript",
            "urn:iki:learn:unit:name:intro:release:id:v1:form:name:transcript",
        ),
        (
            "urn:learn:slide:unit:intro:release:v1:number:1",
            "urn:iki:learn:slide:unit:name:intro:release:id:v1:number:1",
        ),
    ] {
        assert_eq!(
            get(&k, old, &reader()).unwrap(),
            get(&k, new, &reader()).unwrap()
        );
    }
}

#[test]
fn canonical_templates_key_form_and_unit_partitions() {
    assert_eq!(
        ikigai_learn::course::FORM_TEMPLATE,
        "urn:iki:learn:unit:name:{u}:release:id:{r}:form:name:{f}"
    );
    assert_eq!(
        ikigai_learn::course::SLIDE_TEMPLATE,
        "urn:iki:learn:slide:unit:name:{u}:release:id:{r}:number:{n}"
    );
}

/// The sample course's two chapter units, two ranges of one chapter that do not overlap (so a
/// question falls in one only): `retrieval` from `practice-that-sticks` up to, not including,
/// `spacing-it-out`, and `spacing` from there up to, not including, `what-to-try-next`.
#[test]
fn a_chapter_unit_names_its_sections_whole_and_as_a_range() {
    let k = kernel();
    let course = json(&k, "urn:iki:learn:course:id:sample:release:id:v1");
    let reading = &course["modules"][2];
    assert_eq!(reading["name"], "reading");
    assert_eq!(
        reading["units"],
        serde_json::json!([
            "urn:iki:learn:unit:name:retrieval:release:id:v1",
            "urn:iki:learn:unit:name:spacing:release:id:v1",
        ])
    );

    let whole = json(&k, "urn:iki:learn:unit:name:retrieval:release:id:v1");
    assert_eq!(whole["kind"], "mdbook-chapter");
    assert_eq!(whole["mdbook"], "0.5.4");
    assert_eq!(whole["theme"], "base");
    assert_eq!(whole["chapter"], "books/learning/src/practice/retrieval.md");
    assert_eq!(
        whole["range"],
        serde_json::json!({"from": "practice-that-sticks", "to": "spacing-it-out"})
    );
    assert!(
        whole.get("slides").is_none(),
        "a chapter has sections, not slides"
    );
    let anchors = |unit: &serde_json::Value| -> Vec<String> {
        unit["sections"]
            .as_array()
            .unwrap()
            .iter()
            .map(|s| s.as_str().unwrap().rsplit(':').next().unwrap().to_string())
            .collect()
    };
    assert_eq!(
        anchors(&whole),
        ["practice-that-sticks", "retrieval-practice"]
    );
    assert_eq!(
        whole["forms"],
        serde_json::json!({"page": "urn:iki:learn:unit:name:retrieval:release:id:v1:form:name:page"})
    );

    let range = json(&k, "urn:iki:learn:unit:name:spacing:release:id:v1");
    assert_eq!(
        range["range"],
        serde_json::json!({"from": "spacing-it-out", "to": "what-to-try-next"})
    );
    assert_eq!(anchors(&range), ["spacing-it-out", "a-worked-example"]);

    // The page shows only the range.
    let (media, page) = get(
        &k,
        "urn:iki:learn:unit:name:spacing:release:id:v1:form:name:page",
        &reader(),
    )
    .unwrap();
    assert!(media.starts_with("text/html"), "{media}");
    assert!(page.contains("id=\"spacing-it-out\""));
    assert!(page.contains("id=\"a-worked-example\""));
    for outside in [
        "practice-that-sticks",
        "retrieval-practice",
        "what-to-try-next",
    ] {
        assert!(!page.contains(&format!("id=\"{outside}\"")), "{outside}");
    }
    let (_, whole_page) = get(
        &k,
        "urn:iki:learn:unit:name:retrieval:release:id:v1:form:name:page",
        &reader(),
    )
    .unwrap();
    assert!(whole_page.contains("id=\"retrieval-practice\""));
    assert!(!whole_page.contains("id=\"spacing-it-out\""));
    // Both pages load the same local course theme as the last stylesheet.
    for html in [&page, &whole_page] {
        let theme = html
            .find("href=\"../../../../assets/sample/retrieval/ikigai-learn-theme-")
            .expect("the theme sheet");
        assert!(
            html.rfind("rel=\"stylesheet\"").unwrap() < theme,
            "the theme is not the last stylesheet"
        );
        assert!(!html.contains("cdn.jsdelivr.net") && !html.contains("cdnjs"));
    }
}

#[test]
fn each_section_names_its_source_and_heading() {
    let k = kernel();
    for (u, a, heading, level) in [
        (
            "retrieval",
            "practice-that-sticks",
            "Practice that sticks",
            1,
        ),
        ("retrieval", "retrieval-practice", "Retrieval practice", 2),
        ("spacing", "spacing-it-out", "Spacing it out", 2),
        ("spacing", "a-worked-example", "A worked example", 2),
    ] {
        let s = json(
            &k,
            &format!("urn:iki:learn:section:unit:name:{u}:release:id:v1:anchor:name:{a}"),
        );
        assert_eq!(s["heading"], heading);
        assert_eq!(s["level"], level);
        assert_eq!(s["source"], "books/learning/src/practice/retrieval.md");
        assert_eq!(
            s["html"],
            format!("urn:iki:learn:unit:name:{u}:release:id:v1:form:name:page#{a}")
        );
    }
    // Outside the range, a deck, an unknown anchor, a deck's form on a chapter: not found.
    for iri in [
        "urn:iki:learn:section:unit:name:spacing:release:id:v1:anchor:name:retrieval-practice",
        "urn:iki:learn:section:unit:name:spacing:release:id:v1:anchor:name:what-to-try-next",
        "urn:iki:learn:section:unit:name:retrieval:release:id:v1:anchor:name:nope",
        "urn:iki:learn:section:unit:name:intro:release:id:v1:anchor:name:welcome",
        "urn:iki:learn:unit:name:retrieval:release:id:v1:form:name:slides",
        "urn:iki:learn:unit:name:intro:release:id:v1:form:name:page",
    ] {
        assert!(
            matches!(get(&k, iri, &reader()), Err(Error::NotFound(_))),
            "{iri}"
        );
    }
    assert!(matches!(
        get(
            &k,
            "urn:iki:learn:section:unit:name:retrieval:release:id:v1:anchor:name:..",
            &reader()
        ),
        Err(Error::InvalidArgument { .. })
    ));
    // The capability rules are the slides': the published grant, and nothing less.
    let iri = "urn:iki:learn:section:unit:name:spacing:release:id:v1:anchor:name:spacing-it-out";
    let course_only = Capability::root().attenuate([CAP_COURSE_READ]);
    assert!(matches!(get(&k, iri, &course_only), Err(Error::Denied(_))));
    get(&k, iri, &reader()).unwrap();
    let request = Request::new(Verb::Source, Iri::parse(iri).unwrap());
    assert!(k.is_cached(&request, &reader()), "{iri}");
}

#[test]
fn the_section_template_is_keyed() {
    assert_eq!(
        course::SECTION_TEMPLATE,
        "urn:iki:learn:section:unit:name:{u}:release:id:{r}:anchor:name:{a}"
    );
}
