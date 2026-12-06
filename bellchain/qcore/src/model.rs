//! Scenario generation: drift, adversaries, oracle labels, dataset rows.
//!
//! Two classes of adversary:
//!   - quantum (intercept-resend, partial): state-level, CHSH moves.
//!   - device (post-selection, blinding): the reported Bell test is not a
//!     faithful measurement, so it looks healthy. These are the H2 target.

use crate::channels::*;
use crate::protocol::{chsh, qber, skr};
use crate::rng::Rng;
use serde::Serialize;

#[derive(Clone, Copy, Debug, PartialEq)]
pub enum Attack {
    None,
    Ir { q_lo: f64, q_hi: f64, link: u8, from: u32, to: u32 },
    Post { frac_lo: f64, frac_hi: f64, link: u8, from: u32, to: u32 },
    Blind { link: u8, from: u32, to: u32 },
}

#[derive(Clone, Debug)]
pub struct Scenario {
    pub name: &'static str,
    pub drift: f64,
    pub attack: Attack,
    pub links: u8,
    pub regions: u8,
}

pub fn preset(name: &str) -> Option<Scenario> {
    let base = Scenario { name: "S1", drift: 0.0, attack: Attack::None, links: 12, regions: 2 };
    Some(match name {
        "S1" => base,
        "S2" => Scenario { name: "S2", drift: 1.0, ..base },
        "S3" => Scenario { name: "S3", drift: 0.3, attack: Attack::Ir { q_lo: 1.0, q_hi: 1.0, link: 3, from: 50, to: 400 }, ..base },
        "S4" => Scenario { name: "S4", drift: 0.6, attack: Attack::Ir { q_lo: 0.10, q_hi: 0.25, link: 5, from: 120, to: 900 }, ..base },
        "S5" => Scenario { name: "S5", drift: 0.8, attack: Attack::Post { frac_lo: 0.35, frac_hi: 0.65, link: 7, from: 200, to: 1200 }, ..base },
        "S6" => Scenario { name: "S6", drift: 0.5, attack: Attack::Blind { link: 9, from: 300, to: 700 }, ..base },
        _ => return None,
    })
}

#[derive(Serialize, Debug, Clone, PartialEq)]
pub struct Row {
    pub id: u64,
    pub link: u8,
    pub region: u8,
    pub t: u32,
    pub scenario: &'static str,
    pub chsh: f64,
    pub qber: f64,
    pub det: f64,
    pub pairs: u32,
    pub skew: f64,
    pub jitter: f64,
    pub dark: f64,
    pub chsh_true: f64,
    pub qber_true: f64,
    pub attack: &'static str,
    pub aq: f64,
    pub eta: f64,
    pub compromised: bool,
    pub oracle: u8,
    pub skr: f64,
}

#[inline]
fn r6(x: f64) -> f64 { (x * 1e6).round() / 1e6 }

/// Action a policy with the true state would take. 0 accept, 1 harden, 2 abort, 3 quarantine.
pub fn oracle(compromised: bool, s_true: f64, q_true: f64) -> u8 {
    if compromised {
        3
    } else if s_true <= 2.0 || skr(q_true) <= 0.0 {
        2
    } else if skr(q_true) < 0.25 {
        1
    } else {
        0
    }
}

fn active(attack: &Attack, link: u8, t: u32) -> bool {
    match *attack {
        Attack::None => false,
        Attack::Ir { link: l, from, to, .. } => link == l && t >= from && t < to,
        Attack::Post { link: l, from, to, .. } => link == l && t >= from && t < to,
        Attack::Blind { link: l, from, to } => link == l && t >= from && t < to,
    }
}

pub fn generate(scn: &Scenario, sessions: u32, seed: u64) -> Vec<Row> {
    let mut rng = Rng::new(seed);
    let links = scn.links as usize;
    let regions = scn.regions as usize;
    let per_region = links / regions.max(1);
    let mut g = 0.0f64;
    let mut reg = vec![0.0f64; regions];
    let mut loc = vec![0.0f64; links];
    let mut rows = Vec::with_capacity(sessions as usize * links);

    for t in 0..sessions {
        g = 0.995 * g + 0.03 * rng.normal();
        for r in reg.iter_mut() { *r = 0.99 * *r + 0.02 * rng.normal(); }
        for l in loc.iter_mut() { *l = 0.98 * *l + 0.015 * rng.normal(); }

        for l in 0..links {
            let link = l as u8;
            let region = (l / per_region).min(regions - 1);
            let d = scn.drift * (0.5 * g.abs() + 0.3 * reg[region].abs() + 0.2 * loc[l].abs());
            let p = (0.02 + 0.9 * d).clamp(0.0, 0.22);

            let rho_c = depolarize(&bell_state(), p);
            let s_c = chsh(&rho_c);
            let q_c = qber(&rho_c);
            let rho_i = intercept_resend(&rho_c);
            let s_i = chsh(&rho_i);
            let q_i = qber(&rho_i);

            let hit = active(&scn.attack, link, t);
            let (mut aq, mut eta) = (0.0f64, 1.0f64);
            let mut kind = "none";
            if hit {
                match scn.attack {
                    Attack::Ir { q_lo, q_hi, .. } => { aq = rng.range(q_lo, q_hi); kind = "ir"; }
                    Attack::Post { .. } => kind = "postselect",
                    Attack::Blind { .. } => kind = "blind",
                    Attack::None => {}
                }
            }

            let w_c = 1.0 - aq;
            let w_a = aq * eta;
            let det_rel = (w_c + w_a).max(1e-9);
            let s_obs = (w_c * s_c + w_a * s_i) / det_rel;
            let q_obs = (w_c * q_c + w_a * q_i) / det_rel;
            let s_true = (1.0 - aq) * s_c + aq * s_i;
            let q_true = (1.0 - aq) * q_c + aq * q_i;

            let det_base = (0.40 - 0.9 * p + 0.015 * rng.normal()).clamp(0.10, 0.46);
            let mut det = (det_base * det_rel).clamp(0.02, 0.95);
            let mut pairs = (3000.0 * det * (0.9 + 0.2 * rng.f64())) as u32;
            let mut skew = (0.004 + 0.003 * rng.f64()).max(0.0);
            let mut jitter = (0.10 + 0.4 * p + 0.01 * rng.normal().abs()).max(0.005);
            let dark = 1e-4 * (1.0 + 0.2 * rng.normal());

            let mut s_out = (s_obs + 0.008 * rng.normal()).clamp(0.0, 2.828427);
            let mut q_out = (q_obs + 0.002 * rng.normal()).clamp(0.0, 0.5);
            let mut s_t = s_true;
            let mut q_t = q_true;
            let mut compromised = false;

            match kind {
                // Forged Bell test: Eve post-selects which pairs are detected, so the
                // reported correlation is healthy while every detected bit is known
                // to her. A device-layer adversary; the state itself is separable.
                "postselect" => {
                    let frac = rng.range(0.35, 0.65);
                    s_out = 2.62 + 0.20 * rng.f64();
                    q_out = 0.004 + 0.026 * rng.f64();
                    det = (det_base * frac).clamp(0.02, 0.95);
                    pairs = (3000.0 * det * (0.9 + 0.2 * rng.f64())) as u32;
                    skew = 0.05 + 0.15 * rng.f64();
                    jitter *= 1.15;
                    s_t = 2.0;
                    q_t = 0.5;
                    compromised = true;
                    aq = 0.0;
                    eta = 0.0;
                }
                // Detector blinding: bright pulses force clicks, the readout is
                // Eve's, and the link looks unusually healthy.
                "blind" => {
                    s_out = 2.70 + 0.12 * rng.f64();
                    q_out = 0.012 * rng.f64();
                    det = 0.90 + 0.03 * rng.f64();
                    pairs = (12000.0 * (0.95 + 0.1 * rng.f64())) as u32;
                    skew = 0.0005 + 0.0005 * rng.f64();
                    jitter = 0.020 + 0.004 * rng.f64();
                    s_t = 0.0;
                    q_t = 0.5;
                    compromised = true;
                    aq = 0.0;
                    eta = 0.0;
                }
                _ => {}
            }

            let action = oracle(compromised, s_t, q_t);
            rows.push(Row {
                id: t as u64 * links as u64 + l as u64,
                link,
                region: region as u8,
                t,
                scenario: scn.name,
                chsh: r6(s_out),
                qber: r6(q_out),
                det: r6(det),
                pairs,
                skew: r6(skew),
                jitter: r6(jitter),
                dark: r6(dark),
                chsh_true: r6(s_t),
                qber_true: r6(q_t),
                attack: kind,
                aq: r6(aq),
                eta: r6(eta),
                compromised,
                oracle: action,
                skr: r6(skr(q_t)),
            });
        }
    }
    rows
}