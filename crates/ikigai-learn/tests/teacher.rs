mod common;

use std::sync::Arc;

use common::{request, Scratch};
use futures::executor::block_on;
use ikigai_core::{
    AsyncFnEndpoint, Capability, Description, EndpointSpace, Error, Exact, Fallback, Iri, Kernel,
    Representation, Request, Verb,
};
use ikigai_learn::teacher::{self, CAP_CLASS_LIST};
use serde_json::{json, Value};

const ID: &str = "t1";
const PERSON: &str = "urn:iki:gonk:person:id:QUFBQUFBQUFB";
const OTHER: &str = "urn:iki:gonk:person:id:QkJCQkJCQkJC";
const CATALOG: &str = "test-catalog/t1.json";

struct TeacherHost {
    kernel: Kernel,
    _root: Scratch,
}

impl TeacherHost {
    fn new() -> Self {
        let root = Scratch::new();
        // A stand-in for the class catalog composition. Changes land through the kernel so
        // the test can verify the real dependency thread from the page and its alias.
        let catalog = EndpointSpace::new().bind(
            Exact::new(teacher::class_list_name(ID)),
            AsyncFnEndpoint::new("test-class-catalog", |inv| {
                Box::pin(async move {
                    let rep = inv
                        .source_granted(&Iri::parse(format!("urn:file:{CATALOG}")).unwrap())
                        .await?;
                    Ok(rep)
                })
            })
            .with_description(
                Description::new("test-class-catalog")
                    .verb(Verb::Source)
                    .requires(CAP_CLASS_LIST),
            ),
        );
        let space = Arc::new(Fallback::new(vec![
            Arc::new(teacher::space([ID, "t2"]).unwrap()),
            Arc::new(catalog),
            Arc::new(ikigai_fs::cacheable_space(root.path())),
        ]));
        let kernel = Kernel::new(space).with_grants(
            &Capability::root(),
            teacher::grants(ID)
                .into_iter()
                .chain(teacher::grants("t2"))
                .chain([(
                    teacher::class_list_name(ID),
                    vec![format!("urn:cap:fs:read:{CATALOG}")],
                )]),
        );
        Self {
            kernel,
            _root: root,
        }
    }

    fn bind(&self, id: &str, person: &str) {
        self.seed(&teacher::person_path(id), person);
    }

    fn seed(&self, path: &str, text: &str) {
        self.call(
            &Capability::root(),
            Verb::Sink,
            &format!("urn:file:{path}"),
            &[("content", text)],
        )
        .unwrap();
    }

    fn call(
        &self,
        cap: &Capability,
        verb: Verb,
        iri: &str,
        args: &[(&str, &str)],
    ) -> ikigai_core::Result<Representation> {
        block_on(self.kernel.issue(request(verb, iri, args), cap))
    }

    fn write(
        &self,
        cap: &Capability,
        id: &str,
        profile: &Value,
    ) -> ikigai_core::Result<Representation> {
        self.call(
            cap,
            Verb::Sink,
            &teacher::name(id),
            &[("content", &profile.to_string())],
        )
    }

    fn read(&self, cap: &Capability, name: &str) -> ikigai_core::Result<String> {
        let rep = self.call(cap, Verb::Source, name, &[])?;
        Ok(String::from_utf8(rep.bytes).unwrap())
    }

    fn cached(&self, cap: &Capability, name: &str) -> bool {
        self.kernel
            .is_cached(&Request::new(Verb::Source, Iri::parse(name).unwrap()), cap)
    }
}

fn public() -> Capability {
    Capability::scoped(Vec::<String>::new())
}

fn owner() -> Capability {
    Capability::scoped([teacher::writer_scope(ID)])
        .with_principal(PERSON)
        .unwrap()
}

fn profile(public: bool) -> Value {
    json!({
        "display_name": "Ada & Friends",
        "bio": "First paragraph.\n\n<em>Plain text</em>",
        "photo_asset": "/assets/portrait.png",
        "topics": ["Rust", "RDF"],
        "links": [{"label": "Teaching notes", "href": "https://example.org/notes?a=1&b=2"}],
        "time_zone": "America/Los_Angeles",
        "public": public
    })
}

fn denied(result: ikigai_core::Result<impl std::fmt::Debug>, detail: &str) {
    let error = result.unwrap_err();
    assert!(
        matches!(&error, Error::Denied(reason) if reason.to_string() == detail),
        "{error}"
    );
}

#[test]
fn an_unknown_teacher_is_not_found_by_the_teacher_door() {
    let h = TeacherHost::new();
    let error = h.read(&public(), &teacher::name(ID)).unwrap_err();
    assert!(
        matches!(&error, Error::NotFound(message) if message == "Check the teacher profile address and try again."),
        "{error}"
    );
}

#[test]
fn only_the_bound_person_with_the_exact_scope_can_write() {
    let h = TeacherHost::new();
    h.bind(ID, PERSON);
    h.bind("t2", PERSON);
    denied(
        h.write(
            &Capability::scoped([teacher::writer_scope(ID)])
                .with_principal(OTHER)
                .unwrap(),
            ID,
            &profile(false),
        ),
        "Sign in as the bound teacher with permission to edit this profile.",
    );
    assert!(matches!(
        h.write(
            &public().with_principal(PERSON).unwrap(),
            ID,
            &profile(false)
        ),
        Err(Error::Denied(_))
    ));
    assert!(matches!(
        h.write(&owner(), "t2", &profile(false)),
        Err(Error::Denied(_))
    ));

    let mut attempted_rebind = profile(false);
    attempted_rebind["person"] = json!(OTHER);
    assert!(matches!(
        h.write(&owner(), ID, &attempted_rebind),
        Err(Error::InvalidArgument { name, detail })
            if name == "content" && detail == "Supply a JSON profile with a display name, bio, topics, links, time zone, and publication setting."
    ));
    h.write(&owner(), ID, &profile(false)).unwrap();
    let fetched: Value =
        serde_json::from_str(&h.read(&owner(), &teacher::name(ID)).unwrap()).unwrap();
    assert_eq!(fetched["person"], PERSON);
    assert_eq!(fetched["id"], teacher::name(ID));
    assert_eq!(
        fetched["persistent_iri"],
        "https://iriref.org/learn/teacher/id/t1"
    );
    assert_eq!(fetched["display_name"], "Ada & Friends");
    for path in [teacher::profile_path(ID), teacher::person_path(ID)] {
        let file = format!("urn:file:{path}");
        assert!(matches!(h.read(&owner(), &file), Err(Error::Denied(_))));
        assert!(matches!(
            h.call(&owner(), Verb::Sink, &file, &[("content", OTHER)]),
            Err(Error::Denied(_))
        ));
    }
}

#[test]
fn the_page_has_semantics_and_lists_only_public_classes_for_visitors() {
    let h = TeacherHost::new();
    h.bind(ID, PERSON);
    h.write(&owner(), ID, &profile(true)).unwrap();
    h.seed(
        CATALOG,
        &json!([
            {"id": "c1", "title": "Rust & RDF", "visibility": "listed"},
            {"id": "c2", "title": "Unlisted Class", "visibility": "unlisted"},
            {"id": "c3", "title": "Private Class", "visibility": "private"}
        ])
        .to_string(),
    );
    let visitor = public();
    let page_iri = "urn:iki:learn:teacher:id:t1:form:name:page";
    let page = h.read(&visitor, page_iri).unwrap();
    assert_eq!(teacher::page_name(ID), page_iri);
    if std::env::var_os("TEACHER_A11Y_FIXTURE").is_some() {
        println!("{page}");
    }
    assert_eq!(
        page,
        h.read(&visitor, &teacher::persistent_iri(ID)).unwrap()
    );
    for markup in [
        "<html lang=\"en\">",
        "<title>Ada &amp; Friends — Teacher profile</title>",
        "<link rel=\"canonical\"",
        "<h1>Ada &amp; Friends</h1>",
        "<p>&lt;em&gt;Plain text&lt;/em&gt;</p>",
        "alt=\"\"",
        "<dt>Time zone</dt><dd>America/Los_Angeles</dd>",
        "<h2>Topics</h2>\n<ul>",
        "<h2>Links</h2>\n<ul>",
        ">Teaching notes</a>",
        "<h2>Classes</h2>\n<ul>",
        ">Rust &amp; RDF</a>",
    ] {
        assert!(page.contains(markup), "Missing {markup} in {page}");
    }
    assert!(!page.contains("Unlisted Class"));
    assert!(!page.contains("Private Class"));
    assert!(!page.contains("<script"));
    assert!(!page.contains(PERSON));
    let atom: Value = serde_json::from_str(&h.read(&visitor, &teacher::name(ID)).unwrap()).unwrap();
    assert!(!atom.as_object().unwrap().contains_key("person"));
    let owned = h.read(&owner(), &teacher::page_name(ID)).unwrap();
    assert!(owned.contains("Unlisted Class"));
    assert!(owned.contains("Private Class"));
    assert!(matches!(
        h.read(&visitor, &teacher::class_list_name(ID)),
        Err(Error::Denied(_))
    ));

    for name in [teacher::page_name(ID), teacher::persistent_iri(ID)] {
        assert!(h.cached(&visitor, &name));
    }
    h.seed(CATALOG, "[]");
    for name in [teacher::page_name(ID), teacher::persistent_iri(ID)] {
        assert!(!h.cached(&visitor, &name));
        let page = h.read(&visitor, &name).unwrap();
        assert!(page.contains("<p>No classes to show.</p>"));
        assert!(!page.contains("Rust &amp; RDF"));
    }
}

#[test]
fn making_the_profile_private_cuts_public_atom_page_and_alias_caches() {
    let h = TeacherHost::new();
    let visitor = public();
    let names = [
        teacher::name(ID),
        teacher::page_name(ID),
        teacher::persistent_iri(ID),
    ];
    let non_owner = public().with_principal(OTHER).unwrap();
    let missing = |cap, name: &str| {
        let error = h.read(cap, name).unwrap_err();
        match error {
            Error::NotFound(message) => message,
            other => panic!("Expected NotFound for {name}, got {other}"),
        }
    };
    for name in &names {
        for cap in [&visitor, &non_owner] {
            assert_eq!(
                missing(cap, name),
                "Check the teacher profile address and try again."
            );
        }
    }
    h.bind(ID, PERSON);
    h.write(&owner(), ID, &profile(true)).unwrap();
    assert!(h
        .read(&visitor, &names[1])
        .unwrap()
        .contains("<p>Class listings are not available.</p>"));
    for name in &names {
        h.read(&visitor, name).unwrap();
        assert!(h.cached(&visitor, name));
    }
    h.write(&owner(), ID, &profile(false)).unwrap();
    for name in &names {
        assert!(!h.cached(&visitor, name));
        h.read(&owner(), name).unwrap();
        for cap in [&visitor, &non_owner] {
            assert_eq!(
                missing(cap, name),
                "Check the teacher profile address and try again."
            );
        }
    }
    assert!(h
        .read(&owner(), &names[1])
        .unwrap()
        .contains("<p>This profile is private.</p>"));
}

#[test]
fn field_errors_tell_the_teacher_what_to_change() {
    let h = TeacherHost::new();
    h.bind(ID, PERSON);
    for (field, value, sentence) in [
        (
            "display_name",
            json!(" "),
            "Enter a display name without control characters.",
        ),
        (
            "bio",
            json!("\u{001b}"),
            "Remove control characters from the bio.",
        ),
        (
            "topics",
            json!([""]),
            "Enter nonempty topics without control characters.",
        ),
        (
            "time_zone",
            json!("PDT"),
            "Use an IANA time zone such as America/Los_Angeles.",
        ),
        (
            "photo_asset",
            json!("https://example.org/tracker.png"),
            "Use a local image path under /assets/.",
        ),
        (
            "photo_asset",
            json!("/assets/../profile"),
            "Use a local image path under /assets/.",
        ),
        (
            "links",
            json!([{"label": "Unsafe link", "href": "javascript:alert(1)"}]),
            "Use labeled HTTPS links without credentials.",
        ),
        (
            "links",
            json!([{"label": "Unsafe link", "href": "https://name:password@example.org"}]),
            "Use labeled HTTPS links without credentials.",
        ),
    ] {
        let mut bad = profile(false);
        bad[field] = value;
        let error = h.write(&owner(), ID, &bad).unwrap_err();
        assert!(
            matches!(&error, Error::InvalidArgument { name, detail } if name == field && detail == sentence),
            "{error}"
        );
    }
    assert!(
        matches!(teacher::space(["ada@example.org"]), Err(Error::InvalidArgument { name, detail })
        if name == "t" && detail == "Use a teacher ID with lowercase letters, digits, and hyphens.")
    );
}

#[test]
fn damaged_state_fails_closed() {
    let h = TeacherHost::new();
    let name = teacher::name(ID);
    h.bind(ID, "ada@example.org");
    assert!(
        matches!(h.read(&public(), &name), Err(Error::Endpoint(message))
        if message == "Ask the host to repair the stored teacher profile.")
    );
    h.bind(ID, PERSON);
    h.seed(&teacher::profile_path(ID), "{}");
    assert!(
        matches!(h.read(&public(), &name), Err(Error::Endpoint(message))
        if message == "Ask the host to repair the stored teacher profile.")
    );
    h.write(&owner(), ID, &profile(true)).unwrap();
    h.seed(CATALOG, "{}");
    assert!(
        matches!(h.read(&public(), &teacher::page_name(ID)), Err(Error::Endpoint(message))
        if message == "Ask the host to repair the teacher's class listing.")
    );
}

fn assert_invalid(result: ikigai_core::Result<Representation>, field: &str, sentence: &str) {
    let error = result.unwrap_err();
    assert!(
        matches!(&error, Error::InvalidArgument { name, detail } if name == field && detail == sentence),
        "{error}"
    );
}

macro_rules! profile_limit {
    ($test:ident, $field:literal, $value:expr, $sentence:literal) => {
        #[test]
        fn $test() {
            let h = TeacherHost::new();
            h.bind(ID, PERSON);
            let mut body = profile(false);
            body[$field] = ($value)(0);
            h.write(&owner(), ID, &body).unwrap();
            body[$field] = ($value)(1);
            assert_invalid(h.write(&owner(), ID, &body), $field, $sentence);
        }
    };
}

profile_limit!(
    display_name_limit,
    "display_name",
    |n: usize| json!("é".repeat(200 + n)),
    "Use no more than 200 characters for the display name."
);
profile_limit!(
    bio_limit,
    "bio",
    |n: usize| json!("é".repeat(10_000 + n)),
    "Use no more than 10,000 characters for the bio."
);
profile_limit!(
    topic_count_limit,
    "topics",
    |n: usize| json!(vec!["Rust"; 32 + n]),
    "List no more than 32 topics."
);
profile_limit!(
    topic_length_limit,
    "topics",
    |n: usize| json!(["é".repeat(100 + n)]),
    "Use no more than 100 characters per topic."
);
profile_limit!(
    link_count_limit,
    "links",
    |n: usize| json!(vec![
        json!({"label": "Notes", "href": "https://example.org/"});
        16 + n
    ]),
    "List no more than 16 links."
);
profile_limit!(
    link_label_limit,
    "links",
    |n: usize| json!([{"label": "é".repeat(200 + n), "href": "https://example.org/"}]),
    "Use no more than 200 characters per link label."
);
profile_limit!(
    link_address_limit,
    "links",
    |n: usize| json!([{"label": "Notes", "href": format!("https://example.org/{}", "a".repeat(2028 + n))}]),
    "Use no more than 2,048 characters per link address."
);
profile_limit!(
    photo_asset_limit,
    "photo_asset",
    |n: usize| json!(format!("/assets/{}", "a".repeat(248 + n))),
    "Use no more than 256 characters for the photo asset path."
);

#[test]
fn content_limit_applies_before_json_parsing() {
    let h = TeacherHost::new();
    h.bind(ID, PERSON);
    let write = |body: &str| {
        h.call(
            &owner(),
            Verb::Sink,
            &teacher::name(ID),
            &[("content", body)],
        )
    };
    let mut body = profile(false).to_string();
    body.push_str(&" ".repeat(65_536 - body.len()));
    write(&body).unwrap();
    // Both valid and malformed oversized JSON must receive the size refusal.
    body.push(' ');
    let sentence = "Keep the profile JSON at or below 64 KiB (65,536 bytes).";
    assert_invalid(write(&body), "content", sentence);
    assert_invalid(write(&"!".repeat(65_537)), "content", sentence);
}
