mod common;

use std::sync::Arc;

use common::{request, Scratch, TestClock, NOW};
use futures::executor::block_on;
use ikigai_core::{Capability, Error, Fallback, Kernel, Representation, Result, Verb};
use ikigai_learn::{class, session};
use serde_json::{json, Value};

const CLASS: &str = "rust";
const HIDDEN: &str = "hidden";
const TEACHER: &str = "t1";

struct Host {
    kernel: Kernel,
    _root: Scratch,
}

impl Host {
    fn new() -> Self {
        let root = Scratch::new();
        let space = Arc::new(Fallback::new(vec![
            Arc::new(session::space_for_classes([CLASS, HIDDEN]).unwrap()),
            Arc::new(class::space([CLASS, HIDDEN]).unwrap()),
            Arc::new(ikigai_tz::space()),
            Arc::new(ikigai_fs::cacheable_space(root.path())),
        ]));
        let kernel = Kernel::with_meta_renderer(space, Arc::new(ikigai_vocab::TurtleRenderer))
            .with_clock(Arc::new(TestClock::new(NOW)))
            .with_grants(
                &Capability::root(),
                class::grants().into_iter().chain(session::grants()),
            );
        let h = Self {
            kernel,
            _root: root,
        };
        h.call(
            &writer(CLASS),
            Verb::Sink,
            &class::name(CLASS),
            &[("content", &offer("listed").to_string())],
        )
        .unwrap();
        h.call(
            &writer(HIDDEN),
            Verb::Sink,
            &class::name(HIDDEN),
            &[("content", &offer("unlisted").to_string())],
        )
        .unwrap();
        h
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

    fn write(&self, class_id: &str, id: &str, body: &Value) -> Result<Representation> {
        self.call(
            &writer(class_id),
            Verb::Sink,
            &session::name(class_id, id),
            &[("content", &body.to_string())],
        )
    }

    fn json(&self, cap: &Capability, address: &str) -> Value {
        let rep = self
            .call(cap, Verb::Source, address, &[])
            .unwrap_or_else(|e| panic!("{address}: {e}"));
        serde_json::from_slice(&rep.bytes).unwrap()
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

fn offer(visibility: &str) -> Value {
    json!({
        "title": "Rust and RDF",
        "course_release": "urn:iki:learn:course:id:sample:release:id:v1.2",
        "teachers": [TEACHER],
        "pacing": "cohort",
        "enrollment_policy": {"kind": "open"},
        "access_basis": "free",
        "capacity": {"kind": "unlimited"},
        "visibility": {"kind": visibility},
        "start": "2026-10-20T00:00:00Z",
        "end": "2026-11-11T00:00:00Z",
        "time_zone": "America/New_York",
        "terms": "Teachers see the display name and contact you choose at enrollment.",
        "layers": []
    })
}

/// Tuesdays at 18:00 New York time, across the end of daylight saving time (2026-11-01),
/// skipping 2026-10-27.
fn lecture() -> Value {
    json!({
        "kind": "lecture",
        "start": "2026-10-20T18:00",
        "duration_minutes": 90,
        "time_zone": "America/New_York",
        "presenter": TEACHER,
        "meeting": "urn:example:meeting:rust",
        "rule": "FREQ=WEEKLY;BYDAY=TU",
        "exdates": ["2026-10-27"]
    })
}

fn office() -> Value {
    json!({
        "kind": "office-hours",
        "start": "2026-10-28T12:00",
        "duration_minutes": 60,
        "time_zone": "America/New_York",
        "presenter": TEACHER,
        "meeting": null,
        "rule": null
    })
}

fn invalid_field(result: Result<Representation>) -> String {
    match result {
        Err(Error::InvalidArgument { name, .. }) => name,
        other => panic!("expected InvalidArgument, got {other:?}"),
    }
}

#[test]
fn a_session_is_an_atom_the_class_teachers_write() {
    let h = Host::new();
    h.write(CLASS, "lecture", &lecture()).unwrap();
    let atom = h.json(&public(), &session::name(CLASS, "lecture"));
    assert_eq!(atom["id"], "urn:iki:learn:class:id:rust:session:id:lecture");
    assert_eq!(atom["class"], "urn:iki:learn:class:id:rust");
    assert_eq!(atom["kind"], "lecture");
    assert_eq!(atom["rule"], "FREQ=WEEKLY;BYDAY=TU");
    assert!(h.cached(&public(), &session::name(CLASS, "lecture")));

    // Only the class's teacher permission writes, and only its own class.
    let denied = h.call(
        &writer(HIDDEN),
        Verb::Sink,
        &session::name(CLASS, "lecture"),
        &[("content", &lecture().to_string())],
    );
    assert!(matches!(denied, Err(Error::Denied(_))), "{denied:?}");
}

#[test]
fn an_occurrence_is_expanded_dst_correct_by_the_shared_resource() {
    let h = Host::new();
    h.write(CLASS, "lecture", &lecture()).unwrap();
    let before = h.json(
        &public(),
        &session::occurrence_name(CLASS, "lecture", "2026-10-20"),
    );
    assert_eq!(before["start"], "2026-10-20T18:00:00-04:00");
    assert_eq!(before["end"], "2026-10-20T19:30:00-04:00");
    assert_eq!(before["kind"], "lecture");
    assert_eq!(before["presenter"], TEACHER);
    assert_eq!(before["meeting"], "urn:example:meeting:rust");
    assert_eq!(
        before["id"],
        "urn:iki:learn:class:id:rust:session:id:lecture:date:2026-10-20"
    );
    // After the clocks fall back: the same wall time, a different offset.
    let after = h.json(
        &public(),
        &session::occurrence_name(CLASS, "lecture", "2026-11-03"),
    );
    assert_eq!(after["start"], "2026-11-03T18:00:00-05:00");
    assert!(h.cached(
        &public(),
        &session::occurrence_name(CLASS, "lecture", "2026-11-03")
    ));

    // A skipped date and a day without a meeting are NotFound; a malformed date is invalid.
    for date in ["2026-10-27", "2026-10-21"] {
        let none = h.call(
            &public(),
            Verb::Source,
            &session::occurrence_name(CLASS, "lecture", date),
            &[],
        );
        assert!(matches!(none, Err(Error::NotFound(_))), "{date}: {none:?}");
    }
    let bad = h.call(
        &public(),
        Verb::Source,
        &session::occurrence_name(CLASS, "lecture", "2026-13-01"),
        &[],
    );
    assert_eq!(invalid_field(bad), "date");
}

#[test]
fn the_schedule_is_every_occurrence_of_every_session_in_order() {
    let h = Host::new();
    h.write(CLASS, "lecture", &lecture()).unwrap();
    h.write(CLASS, "office", &office()).unwrap();
    let address = session::schedule_name(CLASS);
    let rows = h.json(&public(), &address);
    let got: Vec<(String, String)> = rows
        .as_array()
        .unwrap()
        .iter()
        .map(|row| {
            (
                row["session"]
                    .as_str()
                    .unwrap()
                    .rsplit(':')
                    .next()
                    .unwrap()
                    .to_owned(),
                row["start"].as_str().unwrap().to_owned(),
            )
        })
        .collect();
    let want = [
        ("lecture", "2026-10-20T18:00:00-04:00"),
        ("office", "2026-10-28T12:00:00-04:00"),
        ("lecture", "2026-11-03T18:00:00-05:00"),
        ("lecture", "2026-11-10T18:00:00-05:00"),
    ]
    .map(|(s, t)| (s.to_owned(), t.to_owned()));
    assert_eq!(got, want);
    // A directory listing is live, so its compositions cannot safely be cached.
    assert!(!h.cached(&public(), &address));
}

#[test]
fn malformed_sessions_are_invalid_and_unknown_ones_not_found() {
    let h = Host::new();
    let mut rule = lecture();
    rule["rule"] = json!("FREQ=FORTNIGHTLY");
    assert_eq!(invalid_field(h.write(CLASS, "lecture", &rule)), "rule");
    let mut until = lecture();
    until["rule"] = json!("FREQ=WEEKLY;UNTIL=20261201T000000");
    assert_eq!(invalid_field(h.write(CLASS, "lecture", &until)), "rule");
    let mut hourly = lecture();
    hourly["rule"] = json!("FREQ=DAILY;BYHOUR=9,15");
    assert_eq!(invalid_field(h.write(CLASS, "lecture", &hourly)), "rule");
    let mut start = lecture();
    start["start"] = json!("Tuesday at six");
    assert_eq!(invalid_field(h.write(CLASS, "lecture", &start)), "start");
    let mut zone = lecture();
    zone["time_zone"] = json!("Mars/Olympus");
    assert_eq!(invalid_field(h.write(CLASS, "lecture", &zone)), "time_zone");
    let mut presenter = lecture();
    presenter["presenter"] = json!("someone-else");
    assert_eq!(
        invalid_field(h.write(CLASS, "lecture", &presenter)),
        "presenter"
    );
    let mut kind = lecture();
    kind["kind"] = json!("party");
    assert_eq!(invalid_field(h.write(CLASS, "lecture", &kind)), "content");

    for address in [
        session::name(CLASS, "unwritten"),
        session::name(CLASS, "unprovisioned"),
        session::occurrence_name(CLASS, "unwritten", "2026-10-20"),
    ] {
        let missing = h.call(&public(), Verb::Source, &address, &[]);
        assert!(
            matches!(missing, Err(Error::NotFound(_))),
            "{address}: {missing:?}"
        );
    }
}

#[test]
fn sessions_of_a_class_the_caller_cannot_read_are_not_found() {
    let h = Host::new();
    h.write(HIDDEN, "lecture", &lecture()).unwrap();
    for address in [
        session::name(HIDDEN, "lecture"),
        session::occurrence_name(HIDDEN, "lecture", "2026-10-20"),
        session::schedule_name(HIDDEN),
    ] {
        let hidden = h.call(&public(), Verb::Source, &address, &[]);
        assert!(
            matches!(hidden, Err(Error::NotFound(_))),
            "{address}: {hidden:?}"
        );
    }
    let reader = Capability::scoped([class::reader_scope(HIDDEN)]);
    assert_eq!(
        h.json(&reader, &session::schedule_name(HIDDEN))
            .as_array()
            .unwrap()
            .len(),
        3
    );
}

#[test]
fn teacher_can_create_a_session_without_provisioning_its_id() {
    let h = Host::new();
    h.write(CLASS, "new-session", &lecture()).unwrap();
}

#[test]
fn create_delete_and_live_listing_and_schedule() {
    let h = Host::new();
    let list = session::list_name(CLASS);
    let schedule = session::schedule_name(CLASS);
    assert_eq!(h.json(&public(), &list), json!([]));
    assert_eq!(h.json(&public(), &schedule), json!([]));
    assert!(!h.cached(&public(), &list));
    assert!(!h.cached(&public(), &schedule));
    let content = lecture().to_string();
    let address = session::name(CLASS, "new");
    let bad = h.call(
        &writer(CLASS),
        Verb::Sink,
        &address,
        &[("content", &content), ("if-none-match", "other")],
    );
    assert!(
        matches!(bad, Err(Error::InvalidArgument { ref name, ref detail }) if name == "if-none-match" && detail == "Use * to create a session only when its ID is available.")
    );
    h.call(
        &writer(CLASS),
        Verb::Sink,
        &address,
        &[("content", &content), ("if-none-match", "*")],
    )
    .unwrap();
    assert_eq!(h.json(&public(), &list), json!(["new"]));
    assert_eq!(h.json(&public(), &schedule).as_array().unwrap().len(), 3);
    let occurrence = session::occurrence_name(CLASS, "new", "2026-10-20");
    h.json(&public(), &occurrence);
    assert!(h.cached(&public(), &occurrence));
    assert!(matches!(
        h.call(
            &writer(CLASS),
            Verb::Sink,
            &address,
            &[("content", &content), ("if-none-match", "*")]
        ),
        Err(Error::Conflict(_))
    ));
    assert!(matches!(
        h.call(&writer(HIDDEN), Verb::Delete, &address, &[]),
        Err(Error::Denied(_))
    ));
    h.call(&writer(CLASS), Verb::Delete, &address, &[]).unwrap();
    assert_eq!(h.json(&public(), &list), json!([]));
    assert_eq!(h.json(&public(), &schedule), json!([]));
    assert!(matches!(
        h.call(&writer(CLASS), Verb::Delete, &address, &[]),
        Err(Error::NotFound(_))
    ));
    assert!(matches!(
        h.call(
            &public(),
            Verb::Source,
            &session::occurrence_name(CLASS, "new", "2026-10-20"),
            &[]
        ),
        Err(Error::NotFound(_))
    ));
}

#[test]
fn create_is_atomic_and_authorized() {
    let h = Host::new();
    let address = session::name(CLASS, "same");
    let content = lecture().to_string();
    let cap = writer(CLASS);
    let args = [("content", content.as_str()), ("if-none-match", "*")];
    let barrier = std::sync::Barrier::new(2);
    let (a, b) = std::thread::scope(|scope| {
        let run = || {
            barrier.wait();
            h.call(&cap, Verb::Sink, &address, &args)
        };
        let first = scope.spawn(run);
        let second = scope.spawn(run);
        (first.join().unwrap(), second.join().unwrap())
    });
    assert!(
        matches!(
            (&a, &b),
            (Ok(_), Err(Error::Conflict(_))) | (Err(Error::Conflict(_)), Ok(_))
        ),
        "{a:?}, {b:?}"
    );
    for id in ["same", "absent"] {
        assert!(matches!(
            h.call(
                &writer(HIDDEN),
                Verb::Sink,
                &session::name(CLASS, id),
                &args
            ),
            Err(Error::Denied(_))
        ));
    }
    assert!(h
        .call(
            &writer(HIDDEN),
            Verb::Source,
            &session::list_name(HIDDEN),
            &[]
        )
        .is_ok());
    assert!(matches!(
        h.call(
            &writer(CLASS),
            Verb::Source,
            &session::list_name(HIDDEN),
            &[]
        ),
        Err(Error::NotFound(_))
    ));
    assert!(matches!(
        h.call(
            &writer("other"),
            Verb::Sink,
            &session::name("other", "new"),
            &args
        ),
        Err(Error::NotFound(_))
    ));
    for id in ["a.b", "a/b", "a%2Fb"] {
        assert!(
            h.call(&cap, Verb::Sink, &session::name(CLASS, id), &args)
                .is_err(),
            "{id}"
        );
    }
}

#[test]
fn meeting_limit_is_checked_on_write_and_reported_after_dates_grow() {
    let h = Host::new();
    let mut daily = lecture();
    daily["rule"] = json!("FREQ=DAILY");
    daily["exdates"] = json!([]);
    h.write(CLASS, "daily", &daily).unwrap();
    h.write(CLASS, "office", &office()).unwrap();
    let mut long = offer("listed");
    long["end"] = json!("2030-01-01T00:00:00Z");
    h.call(
        &writer(CLASS),
        Verb::Sink,
        &class::name(CLASS),
        &[("content", &long.to_string())],
    )
    .unwrap();
    let result = h.write(CLASS, "another", &daily);
    assert!(
        matches!(result, Err(Error::InvalidArgument { ref name, ref detail }) if name == "rule" && detail == "A session's rule may have at most 1,000 meetings within the class dates; shorten the rule or class dates."),
        "{result:?}"
    );
    let rows = h.json(&public(), &session::schedule_name(CLASS));
    let rows = rows.as_array().unwrap();
    assert_eq!(rows.len(), 2);
    assert_eq!(rows[0]["session"], session::name(CLASS, "office"));
    assert_eq!(rows[1]["session"], session::name(CLASS, "daily"));
    assert_eq!(rows[1]["error"], "This session's rule has more than 1,000 meetings within the class dates; shorten the rule or class dates.");
}

#[test]
fn class_has_at_most_two_hundred_sessions() {
    let h = Host::new();
    for n in 0..199 {
        h.write(CLASS, &format!("s{n:03}"), &office()).unwrap();
    }
    let barrier = std::sync::Barrier::new(2);
    let (a, b) = std::thread::scope(|scope| {
        let first = scope.spawn(|| {
            barrier.wait();
            h.write(CLASS, "last-a", &office())
        });
        let second = scope.spawn(|| {
            barrier.wait();
            h.write(CLASS, "last-b", &office())
        });
        (first.join().unwrap(), second.join().unwrap())
    });
    assert!(
        matches!(
            (&a, &b),
            (Ok(_), Err(Error::InvalidArgument { .. }))
                | (Err(Error::InvalidArgument { .. }), Ok(_))
        ),
        "{a:?}, {b:?}"
    );
    let result = h.write(CLASS, "extra", &office());
    assert!(
        matches!(result, Err(Error::InvalidArgument { ref name, ref detail }) if name == "content" && detail == "A class may have at most 200 sessions; delete a session before adding another."),
        "{result:?}"
    );
    h.write(CLASS, "s000", &office()).unwrap();
    let ids = h.json(&public(), &session::list_name(CLASS));
    assert_eq!(ids.as_array().unwrap().len(), 200);
}
