mod common;

use std::sync::Arc;

use common::{request, Scratch, TestClock, NOW};
use futures::executor::block_on;
use ikigai_core::{Capability, Error, Fallback, Kernel, Representation, Result, Verb};
use ikigai_learn::{class, teacher};
use serde_json::{json, Value};

const IDS: [&str; 6] = ["unlisted", "open", "future", "private", "ending", "spare"];
const TEACHER: &str = "t1";
const PERSON: &str = "urn:iki:gonk:person:id:QUFBQUFBQUFB";
const GROUP: &str = "urn:example:group:study";

struct Host {
    kernel: Kernel,
    clock: Arc<TestClock>,
    _root: Scratch,
}

impl Host {
    fn new() -> Self {
        let root = Scratch::new();
        let space = Arc::new(Fallback::new(vec![
            Arc::new(class::space(IDS).unwrap()),
            Arc::new(teacher::space_with_class_catalog([TEACHER]).unwrap()),
            Arc::new(ikigai_fs::cacheable_space(root.path())),
        ]));
        let clock = Arc::new(TestClock::new(NOW));
        let kernel = Kernel::with_meta_renderer(space, Arc::new(ikigai_vocab::TurtleRenderer))
            .with_clock(clock.clone())
            .with_grants(
                &Capability::root(),
                class::grants().into_iter().chain(teacher::grants(TEACHER)),
            );
        Self {
            kernel,
            clock,
            _root: root,
        }
    }

    fn call(
        &self,
        cap: &Capability,
        verb: Verb,
        target: &str,
        args: &[(&str, &str)],
    ) -> Result<Representation> {
        block_on(self.kernel.issue(request(verb, target, args), cap))
    }

    fn write(&self, cap: &Capability, id: &str, offer: &Value) -> Result<Representation> {
        self.call(
            cap,
            Verb::Sink,
            &class::name(id),
            &[("content", &offer.to_string())],
        )
    }

    fn seed(&self, id: &str, offer: &Value) {
        self.write(&writer(id), id, offer).unwrap();
    }

    fn text(&self, cap: &Capability, address: &str) -> String {
        String::from_utf8(self.call(cap, Verb::Source, address, &[]).unwrap().bytes).unwrap()
    }

    fn json(&self, cap: &Capability, address: &str) -> Value {
        serde_json::from_str(&self.text(cap, address)).unwrap()
    }

    fn ids(&self, cap: &Capability, address: &str) -> Vec<String> {
        self.json(cap, address)
            .as_array()
            .unwrap()
            .iter()
            .map(|row| row["id"].as_str().unwrap().into())
            .collect()
    }

    fn cached(&self, cap: &Capability, address: &str) -> bool {
        self.kernel
            .is_cached(&request(Verb::Source, address, &[]), cap)
    }
}

fn public() -> Capability {
    Capability::scoped(Vec::<String>::new())
}

fn writer(id: &str) -> Capability {
    Capability::scoped([class::writer_scope(id)])
}

fn sample(visibility: Value) -> Value {
    json!({
        "title": "Rust & <RDF>",
        "course_release": "urn:iki:learn:course:id:sample:release:id:v1.2",
        "teachers": [TEACHER],
        "pacing": "hybrid",
        "enrollment_policy": {"kind": "open"},
        "access_basis": "free",
        "capacity": {"kind": "limited", "seats": 1, "waitlist": true},
        "visibility": visibility,
        "start": "2026-11-26T12:00:00Z",
        "end": "2026-11-26T13:00:00Z",
        "time_zone": "America/Los_Angeles",
        "terms": "Before enrolling, read what is shared.\n\nTeachers see the display name and contact you choose at enrollment. Your progress is shared only when you publish it. <script>Not markup</script>",
        "layers": ["urn:example:layer:studio"]
    })
}

fn listed() -> Value {
    sample(json!({"kind": "listed"}))
}

#[test]
fn catalog_exists_and_rechecks_its_clock_at_both_boundaries() {
    let h = Host::new();
    let visitor = public();
    assert!(h.ids(&visitor, "urn:iki:learn:catalog").is_empty());
    h.seed("open", &listed());
    let mut future = listed();
    future["start"] = json!("2026-11-26T13:00:00Z");
    future["end"] = json!("2026-11-26T14:00:00Z");
    h.seed("future", &future);
    let mut ending = listed();
    ending["start"] = json!("2026-11-26T11:00:00Z");
    ending["end"] = json!("2026-11-26T12:00:00Z");
    h.seed("ending", &ending);
    h.seed(
        "private",
        &sample(json!({"kind": "private", "group": GROUP})),
    );
    h.seed("unlisted", &sample(json!({"kind": "unlisted"})));

    h.clock.set(NOW - 1);
    assert_eq!(h.ids(&visitor, class::CATALOG), ["ending"]);
    h.clock.set(NOW);
    for cap in [visitor, Capability::root()] {
        assert_eq!(h.ids(&cap, class::CATALOG), ["open"]);
        assert!(!h.cached(&cap, class::CATALOG));
    }
    h.clock.set(NOW + 3_600_000);
    assert_eq!(h.ids(&public(), class::CATALOG), ["future"]);
    h.clock.set(NOW + 7_200_000);
    assert!(h.ids(&public(), class::CATALOG).is_empty());
}

#[test]
fn scoped_compositions_do_not_disclose_another_class() {
    let h = Host::new();
    h.seed("open", &listed());
    h.seed("unlisted", &sample(json!({"kind": "unlisted"})));
    let mut private = sample(json!({"kind": "private", "group": GROUP}));
    private["enrollment_policy"] = json!({"kind": "group", "group": GROUP});
    h.seed("private", &private);
    let mut unrelated = listed();
    unrelated["course_release"] = json!("urn:iki:learn:course:id:other:release:id:v1");
    unrelated["teachers"] = json!(["t2"]);
    h.seed("future", &unrelated);

    let member = Capability::scoped([class::reader_scope("private")]);
    for (target, expected) in [
        (
            "urn:iki:learn:class:course:id:sample",
            vec!["open", "private"],
        ),
        ("urn:iki:learn:class:teacher:id:t1", vec!["open", "private"]),
    ] {
        assert_eq!(h.ids(&member, target), expected);
        assert_eq!(h.ids(&public(), target), ["open"]);
        assert_eq!(h.ids(&writer("unlisted"), target), ["open", "unlisted"]);
    }
    assert_eq!(
        h.ids(&public(), &class::by_course_name("other")),
        ["future"]
    );
    assert_eq!(h.ids(&public(), &class::by_teacher_name("t2")), ["future"]);
    assert!(h
        .ids(&public(), &class::by_teacher_name("nobody"))
        .is_empty());

    for hidden in ["private", "unlisted", "spare", "unknown"] {
        for target in [
            class::name(hidden),
            class::page_name(hidden),
            class::persistent_iri(hidden),
        ] {
            assert!(
                matches!(
                    h.call(&public(), Verb::Source, &target, &[]),
                    Err(Error::NotFound(message)) if message == "Check the class address and try again."
                ),
                "{target}"
            );
        }
    }
    assert_eq!(
        h.json(&member, &class::name("private"))["visibility"]["group"],
        GROUP
    );
    assert!(matches!(
        h.write(&member, "private", &listed()),
        Err(Error::Denied(_))
    ));
    assert!(matches!(
        h.write(&writer("open"), "private", &listed()),
        Err(Error::Denied(_))
    ));
    for verb in [Verb::Source, Verb::Sink] {
        assert!(matches!(
            h.call(
                &writer("open"),
                verb,
                &format!("urn:file:{}", class::path("open")),
                &[]
            ),
            Err(Error::Denied(_))
        ));
    }
}

#[test]
fn the_page_presents_terms_and_dimensions_as_labeled_plain_text() {
    let h = Host::new();
    let offer = listed();
    h.seed("open", &offer);
    let atom = h.json(&public(), &class::name("open"));
    assert_eq!(atom["id"], "urn:iki:learn:class:id:open");
    assert_eq!(
        atom["persistent_iri"],
        "https://iriref.org/learn/class/id/open"
    );
    for (field, value) in offer.as_object().unwrap() {
        assert_eq!(&atom[field], value);
    }
    let page = h.text(&public(), "urn:iki:learn:class:id:open:form:name:page");
    assert_eq!(
        page,
        h.text(&public(), "https://iriref.org/learn/class/id/open")
    );
    if std::env::var_os("CLASS_A11Y_FIXTURE").is_some() {
        println!("{page}");
    }
    for text in [
        "<html lang=\"en\">",
        "<title>Rust &amp; &lt;RDF&gt; — Class</title>",
        "<link rel=\"canonical\" href=\"https&#x3A;&#x2F;&#x2F;iriref&#x2E;org&#x2F;learn&#x2F;class&#x2F;id&#x2F;open\">",
        "<main",
        "<h1>Rust &amp; &lt;RDF&gt;</h1>",
        "<dt>Course release</dt><dd>urn:iki:learn:course:id:sample:release:id:v1.2</dd>",
        "<dt>Pacing</dt><dd>Hybrid</dd>",
        "<dt>Enrollment policy</dt><dd>Open</dd>",
        "<dt>Access basis</dt><dd>Free</dd>",
        "<dt>Capacity</dt><dd>1 seat (with a waitlist)</dd>",
        "<dt>Visibility</dt><dd>Listed</dd>",
        "<dt>Start (UTC)</dt><dd>2026-11-26T12:00:00Z</dd>",
        "<dt>End (UTC)</dt><dd>2026-11-26T13:00:00Z</dd>",
        "<dt>Class time zone</dt><dd>America/Los_Angeles</dd>",
        "<h2>Teachers</h2>\n<ul>\n<li>t1</li>",
        "<h2>Terms</h2>",
        "what is shared.</p>\n<p style=\"white-space:pre-wrap\">Teachers see",
        "&lt;script&gt;Not markup&lt;/script&gt;",
        "<h2>Layers</h2>\n<ul>\n<li>urn:example:layer:studio</li>",
    ] {
        assert!(page.contains(text), "Missing {text}");
    }
    assert!(!page.contains("<script>"));
}

#[test]
fn missing_atoms_and_visibility_changes_cut_cached_compositions_and_faces() {
    let h = Host::new();
    let visitor = public();
    h.seed("future", &listed());
    let other_atom = class::name("future");
    h.text(&visitor, &other_atom);
    let other_page = class::page_name("future");
    h.text(&visitor, &other_page);
    let teacher_list = class::by_teacher_name(TEACHER);
    let course_list = class::by_course_name("sample");
    let faces = [
        class::name("open"),
        class::page_name("open"),
        class::persistent_iri("open"),
    ];

    for list in [&teacher_list, &course_list] {
        assert_eq!(h.ids(&visitor, list), ["future"]);
    }
    h.seed("open", &listed());
    for address in &faces {
        h.text(&visitor, address);
        assert!(h.cached(&visitor, address));
    }
    for list in [&teacher_list, &course_list] {
        assert_eq!(h.ids(&visitor, list), ["future", "open"]);
        assert!(h.cached(&visitor, list));
    }

    h.seed("open", &sample(json!({"kind": "private", "group": GROUP})));
    assert!(h.cached(&visitor, &other_atom));
    assert!(h.cached(&visitor, &other_page));
    for address in &faces {
        assert!(!h.cached(&visitor, address));
        assert!(matches!(
            h.call(&visitor, Verb::Source, address, &[]),
            Err(Error::NotFound(_))
        ));
    }
    for list in [&teacher_list, &course_list] {
        assert!(!h.cached(&visitor, list));
        assert_eq!(h.ids(&visitor, list), ["future"]);
    }
    h.seed("open", &listed());
    for list in [&teacher_list, &course_list] {
        assert_eq!(h.ids(&visitor, list), ["future", "open"]);
    }
}

#[test]
fn the_real_teacher_page_uses_the_callers_class_authority() {
    let h = Host::new();
    h.call(
        &Capability::root(),
        Verb::Sink,
        &format!("urn:file:{}", teacher::person_path(TEACHER)),
        &[("content", PERSON)],
    )
    .unwrap();
    let owner = Capability::scoped([
        teacher::writer_scope(TEACHER),
        class::writer_scope("unlisted"),
    ])
    .with_principal(PERSON)
    .unwrap();
    let profile = json!({
        "display_name": "Test Teacher", "bio": "", "topics": [], "links": [],
        "time_zone": "America/Los_Angeles", "public": true
    });
    h.call(
        &owner,
        Verb::Sink,
        &teacher::name(TEACHER),
        &[("content", &profile.to_string())],
    )
    .unwrap();
    let mut hidden = sample(json!({"kind": "unlisted"}));
    hidden["title"] = json!("Hidden Class");
    h.seed("unlisted", &hidden);
    h.seed("open", &listed());
    let address = teacher::page_name(TEACHER);
    let page = h.text(&public(), &address);
    assert!(page.contains("Rust &amp; &lt;RDF&gt;"));
    assert!(!page.contains("Hidden Class"));
    assert!(h.text(&owner, &address).contains("Hidden Class"));
    h.seed("open", &hidden);
    assert!(!h
        .text(&public(), &address)
        .contains("Rust &amp; &lt;RDF&gt;"));
    assert!(!h.text(&owner, &address).contains("Rust &amp; &lt;RDF&gt;"));
}

fn assert_invalid(result: Result<Representation>, field: &str, sentence: &str) {
    match result.unwrap_err() {
        Error::InvalidArgument { name, detail } => {
            assert_eq!(name, field);
            assert_eq!(detail, sentence);
        }
        other => panic!("Expected InvalidArgument for {field}, got {other}"),
    }
}

#[test]
fn invalid_fields_are_named_and_do_not_replace_a_class() {
    let h = Host::new();
    let good = listed();
    let teacher = writer("open");
    h.seed("open", &good);
    let cases = [
        ("title", json!("x".repeat(201)), "Use no more than 200 characters for the class title."),
        ("title", json!("\u{001b}"), "Enter a class title without control characters."),
        ("course_release", json!("x".repeat(513)), "Use no more than 512 bytes for the course release address."),
        ("course_release", json!("urn:iki:learn:course:id:sample"), "Use a keyed learn course release address."),
        ("teachers", json!(vec!["t"; 33]), "List no more than 32 teachers."),
        ("teachers", json!(["t1", "t1"]), "List at least one distinct teacher ID using lowercase letters, digits, and hyphens."),
        ("enrollment_policy", json!({"kind": "group", "group": "x".repeat(257)}), "Use no more than 256 bytes for the enrollment group address."),
        ("enrollment_policy", json!({"kind": "group", "group": "relative/group"}), "Use the absolute address of the gonk enrollment group."),
        ("visibility", json!({"kind": "private", "group": "x".repeat(257)}), "Use no more than 256 bytes for the private audience group address."),
        ("visibility", json!({"kind": "private", "group": ""}), "Use the absolute address of the gonk audience group."),
        ("capacity", json!({"kind": "limited", "seats": 0, "waitlist": false}), "Enter at least one seat for limited capacity."),
        ("start", json!("2026-02-30T00:00:00Z"), "Use a UTC start such as 2026-11-26T12:00:00Z."),
        ("end", json!("2026-11-26T13:00:00+00:00"), "Use a UTC end such as 2026-11-26T13:00:00Z."),
        ("end", json!(good["start"]), "Set the class end after its start."),
        ("time_zone", json!("x".repeat(129)), "Use no more than 128 bytes for the time zone."),
        ("time_zone", json!("UTC-8"), "Use an IANA time zone such as America/Los_Angeles."),
        ("terms", json!("x".repeat(10_001)), "Use no more than 10,000 characters for the class terms."),
        ("terms", json!("   \t"), "Enter class terms that explain what is shared, with whom, and when, without control characters."),
        ("layers", json!(vec!["urn:example:layer"; 33]), "List no more than 32 layers."),
        ("layers", json!(["x".repeat(2_049)]), "Use no more than 2,048 bytes per layer address."),
        ("layers", json!(["relative/path"]), "List distinct layers by their absolute addresses."),
    ];
    for (field, value, sentence) in cases {
        let mut invalid = good.clone();
        invalid[field] = value;
        assert_invalid(h.write(&teacher, "open", &invalid), field, sentence);
    }
    assert_invalid(
        h.call(
            &teacher,
            Verb::Sink,
            &class::name("open"),
            &[("content", &"x".repeat(65_537))],
        ),
        "content",
        "Keep the class JSON at or below 64 KiB (65,536 bytes).",
    );
    for (field, value) in [
        ("pacing", json!("timed")),
        ("access_basis", json!("identity")),
        ("capacity", json!({"kind": "unlimited", "waitlist": true})),
        ("visibility", json!({"kind": "private"})),
        ("owner", json!("urn:example:owner")),
    ] {
        let mut invalid = good.clone();
        invalid[field] = value;
        assert_invalid(
            h.write(&teacher, "open", &invalid),
            "content", "Supply class JSON with a title, course release, teachers, policy, dates, time zone, terms, and layers.",
        );
    }
    assert_invalid(
        class::space(["../class"]).map(|_| unreachable!()),
        "id",
        "Use a class ID with lowercase letters, digits, and hyphens.",
    );
    assert_invalid(
        h.call(
            &public(),
            Verb::Source,
            &class::by_teacher_name("UPPER"),
            &[],
        ),
        "id",
        "Use a teacher ID with lowercase letters, digits, and hyphens.",
    );
    assert_invalid(
        h.call(&public(), Verb::Source, &class::by_course_name("a..b"), &[]),
        "id",
        "Use a course ID with letters, digits, dots, underscores, and hyphens.",
    );
    assert_eq!(
        h.json(&public(), &class::name("open"))["terms"],
        good["terms"]
    );
}

#[test]
fn every_decided_dimension_round_trips() {
    let h = Host::new();
    for (pacing, enrollment, access, capacity) in [
        (
            "self-paced",
            json!({"kind": "open"}),
            "free",
            json!({"kind": "unlimited"}),
        ),
        (
            "hybrid",
            json!({"kind": "approval"}),
            "bought-singly",
            json!({"kind": "limited", "seats": 1, "waitlist": false}),
        ),
        (
            "cohort",
            json!({"kind": "invitation"}),
            "organization-seat",
            json!({"kind": "limited", "seats": 7, "waitlist": true}),
        ),
        (
            "self-paced",
            json!({"kind": "group", "group": GROUP}),
            "contract",
            json!({"kind": "unlimited"}),
        ),
    ] {
        let mut offer = listed();
        offer["pacing"] = json!(pacing);
        offer["enrollment_policy"] = enrollment;
        offer["access_basis"] = json!(access);
        offer["capacity"] = capacity;
        h.seed("open", &offer);
        let atom = h.json(&public(), &class::name("open"));
        for field in [
            "pacing",
            "enrollment_policy",
            "access_basis",
            "capacity",
            "visibility",
        ] {
            assert_eq!(atom[field], offer[field]);
        }
        // The catalog describes offerings without pretending to decide admission.
        assert_eq!(h.ids(&public(), class::CATALOG), ["open"]);
    }
}

#[test]
fn storage_and_kernel_discovery_respect_the_same_class_boundary() {
    let h = Host::new();
    h.seed(
        "private",
        &sample(json!({"kind": "private", "group": GROUP})),
    );
    let [(read_storage, _), (write_storage, _)] = class::grants();
    let visitor = public();
    let address = &class::name("private");
    assert!(matches!(
        h.call(&visitor, Verb::Source, &read_storage, &[("id", "private")]),
        Err(Error::NotFound(message)) if message == "Check the class address and try again."
    ));
    assert!(matches!(
        h.call(&writer("open"), Verb::Sink, &write_storage, &[("id", "private"), ("content", &listed().to_string())]),
        Err(Error::Denied(denial)) if denial.message() == "Use the teacher permission for this class to edit it."
    ));
    assert_invalid(
        h.call(
            &visitor,
            Verb::Source,
            &read_storage,
            &[("id", "../private")],
        ),
        "id",
        "Use a class ID with lowercase letters, digits, and hyphens.",
    );
    assert!(matches!(
        h.call(&writer("private"), Verb::Delete, address, &[]),
        Err(Error::Unsupported { verb: Some(Verb::Delete), detail })
            if detail == "Use an operation advertised for this class address."
    ));
    let inspector = Capability::scoped(["urn:cap:kernel:inspect"]);
    for kernel_list in [
        "urn:kernel:catalog",
        "urn:kernel:actions",
        "urn:kernel:topology",
    ] {
        let text = h.text(&inspector, kernel_list);
        assert!(text.contains("learn-class") || text.contains("urn:iki:learn:class:"));
        assert!(!text.contains(address));
        assert!(!text.contains("class/private/class.json"));
        // No provisioned class, whatever its visibility, is named by its storage path:
        // the kernel lists each delegation's scopes, so they must not carry IDs.
        for id in IDS {
            assert!(!text.contains(&class::path(id)), "{kernel_list} names {id}");
        }
    }

    // A malformed private file must not replace a public miss with a disclosure.
    h.call(
        &Capability::root(),
        Verb::Sink,
        &format!("urn:file:{}", class::path("private")),
        &[("content", "{ broken")],
    )
    .unwrap();
    assert!(matches!(
        h.call(&visitor, Verb::Source, address, &[]),
        Err(Error::NotFound(message)) if message == "Check the class address and try again."
    ));
    assert!(matches!(
        h.call(&writer("private"), Verb::Source, address, &[]),
        Err(Error::Endpoint(message)) if message == "Ask the host to repair the stored class."
    ));
}

#[test]
fn the_directory_grant_reaches_only_provisioned_classes() {
    // The storage grants cover the class directory, so the doors' own ID check is what
    // keeps an unprovisioned class file out of reach, even for that class's teacher.
    let h = Host::new();
    h.call(
        &Capability::root(),
        Verb::Sink,
        &format!("urn:file:{}", class::path("rogue")),
        &[("content", &listed().to_string())],
    )
    .unwrap();
    let [(read_storage, _), (write_storage, _)] = class::grants();
    let teacher = writer("rogue");
    for target in [
        class::name("rogue"),
        class::page_name("rogue"),
        class::persistent_iri("rogue"),
    ] {
        assert!(
            matches!(
                h.call(&teacher, Verb::Source, &target, &[]),
                Err(Error::NotFound(message)) if message == "Check the class address and try again."
            ),
            "{target}"
        );
    }
    assert!(matches!(
        h.call(&teacher, Verb::Source, &read_storage, &[("id", "rogue")]),
        Err(Error::NotFound(message)) if message == "Check the class address and try again."
    ));
    assert!(matches!(
        h.call(&teacher, Verb::Sink, &write_storage, &[("id", "rogue"), ("content", &listed().to_string())]),
        Err(Error::NotFound(message)) if message == "Check the class address and try again."
    ));
    assert!(matches!(
        h.write(&teacher, "rogue", &listed()),
        Err(Error::NotFound(message)) if message == "Check the class address and try again."
    ));
}

#[test]
fn the_catalog_requires_a_kernel_clock() {
    let kernel = Kernel::new(Arc::new(class::space([]).unwrap()));
    assert!(matches!(
        block_on(kernel.issue(request(Verb::Source, class::CATALOG, &[]), &public())),
        Err(Error::Endpoint(message)) if message == "Ask the host to configure a clock for the class catalog."
    ));
}
