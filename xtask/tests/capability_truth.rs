#[test]
fn json_membership_does_not_snapshot_pairs() {
    let source = include_str!("../../std/json/json.lu");
    let body = source
        .split("fn obj_has(")
        .nth(1)
        .expect("private membership helper")
        .split("\n}")
        .next()
        .unwrap();
    assert!(
        !body.contains(".pairs()"),
        "membership snapshots every entry"
    );
}

#[test]
fn generic_container_contracts_do_not_claim_parse_failure() {
    for (name, source) in [
        ("set", include_str!("../../std/set/set.lu")),
        ("deque", include_str!("../../std/deque/deque.lu")),
    ] {
        assert!(
            !source.contains("E0201"),
            "{name} claims generic data fails to parse"
        );
        assert!(
            !source.contains("does not parse"),
            "{name} claims generic data fails to parse"
        );
    }
}
