use qcore::mat::mix4;
use qcore::model::{generate, preset};
use qcore::protocol::{chsh, golden, qber};

#[test]
fn textbook_numbers() {
    let g = golden();
    assert!((g[0].0 - 2.828427).abs() < 1e-5, "clean S = {}", g[0].0);
    assert!(g[0].1.abs() < 1e-9, "clean QBER = {}", g[0].1);
    assert!((g[1].0 - 1.414214).abs() < 1e-5, "IR S = {}", g[1].0);
    assert!((g[1].1 - 0.25).abs() < 1e-9, "IR QBER = {}", g[1].1);
    assert!((g[2].0 - 2.545584).abs() < 1e-4, "depol S = {}", g[2].0);
    assert!((g[2].1 - 0.05).abs() < 1e-9, "depol QBER = {}", g[2].1);
    assert!((g[3].0 - 2.404210).abs() < 1e-4, "partial S = {}", g[3].0);
    assert!((g[3].1 - 0.075).abs() < 1e-9, "partial QBER = {}", g[3].1);
}

#[test]
fn no_violation_without_entanglement() {
    let b = qcore::channels::bell_state();
    let sep = mix4(&b, &b, 0.0);
    assert!(chsh(&sep) > 2.8);
    let ir = qcore::channels::intercept_resend(&b);
    assert!(chsh(&ir) <= 2.0 + 1e-9);
    assert!((qber(&ir) - 0.25).abs() < 1e-9);
}

#[test]
fn generation_is_deterministic() {
    let scn = preset("S5").unwrap();
    let a = generate(&scn, 120, 11);
    let b = generate(&scn, 120, 11);
    assert_eq!(serde_json::to_string(&a).unwrap(), serde_json::to_string(&b).unwrap());
    let c = generate(&scn, 120, 12);
    assert_ne!(serde_json::to_string(&a).unwrap(), serde_json::to_string(&c).unwrap());
}

#[test]
fn scenarios_label_sensibly() {
    let clean = generate(&preset("S1").unwrap(), 60, 3);
    assert!(clean.iter().all(|r| r.oracle == 0 || r.oracle == 1));
    let ir = generate(&preset("S3").unwrap(), 460, 3);
    assert!(ir.iter().any(|r| r.oracle == 2));
    let post = generate(&preset("S5").unwrap(), 300, 3);
    let q = post.iter().filter(|r| r.oracle == 3).count();
    assert!(q > 0, "S5 should quarantine at least once");
    assert!(post.iter().filter(|r| r.attack == "postselect").all(|r| r.oracle != 0));
}