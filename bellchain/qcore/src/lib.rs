//! qcore — E91 density-matrix core. Physics decides, not dice.

pub mod cplx {
    #[derive(Clone, Copy, Debug, Default, PartialEq)]
    pub struct C {
        pub re: f64,
        pub im: f64,
    }
    impl C {
        pub const ZERO: C = C { re: 0.0, im: 0.0 };
        pub const ONE: C = C { re: 1.0, im: 0.0 };
        pub const fn new(re: f64, im: f64) -> Self { C { re, im } }
        pub fn add(self, o: C) -> C { C { re: self.re + o.re, im: self.im + o.im } }
        pub fn mul(self, o: C) -> C {
            C { re: self.re * o.re - self.im * o.im, im: self.re * o.im + self.im * o.re }
        }
        pub fn conj(self) -> C { C { re: self.re, im: -self.im } }
        pub fn scale(self, s: f64) -> C { C { re: self.re * s, im: self.im * s } }
    }
}

pub mod mat {
    use crate::cplx::C;
    pub type M2 = [C; 4];
    pub type M4 = [C; 16];

    pub const I2: M2 = [C::ONE, C::ZERO, C::ZERO, C::ONE];

    #[inline]
    pub const fn idx(i: usize, j: usize) -> usize { i * 4 + j }

    pub fn zero4() -> M4 { [C::ZERO; 16] }

    pub fn identity4() -> M4 {
        let mut m = zero4();
        for i in 0..4 { m[idx(i, i)] = C::ONE; }
        m
    }

    pub fn add4(a: &M4, b: &M4) -> M4 {
        let mut o = zero4();
        for i in 0..16 { o[i] = a[i].add(b[i]); }
        o
    }

    pub fn scale4(a: &M4, s: f64) -> M4 {
        let mut o = zero4();
        for i in 0..16 { o[i] = a[i].scale(s); }
        o
    }

    pub fn mix4(a: &M4, b: &M4, t: f64) -> M4 {
        let mut o = zero4();
        for i in 0..16 { o[i] = a[i].scale(1.0 - t).add(b[i].scale(t)); }
        o
    }

    pub fn matmul(a: &M4, b: &M4) -> M4 {
        let mut o = zero4();
        for i in 0..4 {
            for j in 0..4 {
                let mut acc = C::ZERO;
                for k in 0..4 { acc = acc.add(a[idx(i, k)].mul(b[idx(k, j)])); }
                o[idx(i, j)] = acc;
            }
        }
        o
    }

    pub fn dag(a: &M4) -> M4 {
        let mut o = zero4();
        for i in 0..4 {
            for j in 0..4 { o[idx(i, j)] = a[idx(j, i)].conj(); }
        }
        o
    }

    pub fn trace(a: &M4) -> C {
        let mut t = C::ZERO;
        for i in 0..4 { t = t.add(a[idx(i, i)]); }
        t
    }

    pub fn kron2(a: &M2, b: &M2) -> M4 {
        let mut o = zero4();
        for i in 0..2 {
            for j in 0..2 {
                for p in 0..2 {
                    for q in 0..2 {
                        o[idx(2 * i + p, 2 * j + q)] = a[2 * i + j].mul(b[2 * p + q]);
                    }
                }
            }
        }
        o
    }

    pub fn apply(rho: &M4, k: &M4) -> M4 { matmul(&matmul(k, rho), &dag(k)) }

    /// Real part of Tr(rho (A x B)); A and B are Hermitian observables.
    pub fn expect(rho: &M4, a: &M2, b: &M2) -> f64 { trace(&matmul(rho, &kron2(a, b))).re }

    pub fn outer(v: &[C; 2]) -> M2 {
        [v[0].mul(v[0].conj()), v[0].mul(v[1].conj()), v[1].mul(v[0].conj()), v[1].mul(v[1].conj())]
    }

    /// cos(theta) Z + sin(theta) X
    pub fn obs2(theta: f64) -> M2 {
        let (c, s) = (theta.cos(), theta.sin());
        [C::new(c, 0.0), C::new(s, 0.0), C::new(s, 0.0), C::new(-c, 0.0)]
    }
}

pub mod channels {
    use crate::cplx::C;
    use crate::mat::*;

    #[derive(Clone, Copy, PartialEq, Eq)]
    pub enum Qubit { A, B }
    #[derive(Clone, Copy, PartialEq, Eq)]
    pub enum Basis { Z, X }

    pub fn bell_state() -> M4 {
        let s = 1.0 / 2f64.sqrt();
        let v = [s, 0.0, 0.0, s];
        let mut rho = zero4();
        for i in 0..4 {
            for j in 0..4 { rho[idx(i, j)] = C::new(v[i] * v[j], 0.0); }
        }
        rho
    }

    /// (1-p) rho + p I/4  — isotropic depolarising, two qubits.
    pub fn depolarize(rho: &M4, p: f64) -> M4 {
        let p = p.clamp(0.0, 1.0);
        mix4(rho, &scale4(&identity4(), 0.25), p)
    }

    fn basis_vectors(basis: Basis) -> [[C; 2]; 2] {
        let h = 1.0 / 2f64.sqrt();
        match basis {
            Basis::Z => [[C::ONE, C::ZERO], [C::ZERO, C::ONE]],
            Basis::X => [[C::new(h, 0.0), C::new(h, 0.0)], [C::new(h, 0.0), C::new(-h, 0.0)]],
        }
    }

    /// Measure-and-resend on one qubit, averaged over outcomes.
    pub fn dephase_qubit(rho: &M4, which: Qubit, basis: Basis) -> M4 {
        let mut out = zero4();
        for v in basis_vectors(basis) {
            let proj = outer(&v);
            let full = match which {
                Qubit::A => kron2(&proj, &I2),
                Qubit::B => kron2(&I2, &proj),
            };
            out = add4(&out, &apply(rho, &full));
        }
        out
    }

    /// Eve measures both qubits in one random basis and resends the outcomes.
    pub fn intercept_resend(rho: &M4) -> M4 {
        let z = dephase_qubit(&dephase_qubit(rho, Qubit::A, Basis::Z), Qubit::B, Basis::Z);
        let x = dephase_qubit(&dephase_qubit(rho, Qubit::A, Basis::X), Qubit::B, Basis::X);
        mix4(&z, &x, 0.5)
    }

    /// Amplitude damping on one qubit (photon loss / relaxation).
    pub fn amplitude_damping(rho: &M4, g: f64, which: Qubit) -> M4 {
        let g = g.clamp(0.0, 1.0);
        let s = (1.0 - g).sqrt();
        let k0: M2 = [C::ONE, C::ZERO, C::ZERO, C::new(s, 0.0)];
        let k1: M2 = [C::ZERO, C::new(g.sqrt(), 0.0), C::ZERO, C::ZERO];
        let mut out = zero4();
        for k in [k0, k1] {
            let full = match which {
                Qubit::A => kron2(&k, &I2),
                Qubit::B => kron2(&I2, &k),
            };
            out = add4(&out, &apply(rho, &full));
        }
        out
    }
}

pub mod protocol {
    use crate::channels::{bell_state, intercept_resend};
    use crate::cplx::C;
    use crate::mat::*;
    use std::f64::consts::PI;

    pub const A1: f64 = 0.0;
    pub const A2: f64 = PI / 2.0;
    pub const B1: f64 = PI / 4.0;
    pub const B2: f64 = -PI / 4.0;

    pub fn chsh(rho: &M4) -> f64 {
        expect(rho, &obs2(A1), &obs2(B1)) + expect(rho, &obs2(A1), &obs2(B2))
            + expect(rho, &obs2(A2), &obs2(B1)) - expect(rho, &obs2(A2), &obs2(B2))
    }

    pub fn qber(rho: &M4) -> f64 {
        let d0 = [C::ONE, C::ZERO, C::ZERO, C::ZERO];
        let d1 = [C::ZERO, C::ZERO, C::ZERO, C::ONE];
        let p01 = kron2(&d0, &d1);
        let p10 = kron2(&d1, &d0);
        let bad = add4(&p01, &p10);
        trace(&matmul(rho, &bad)).re.clamp(0.0, 1.0)
    }

    pub fn h2(p: f64) -> f64 {
        if p <= 0.0 || p >= 1.0 { 0.0 } else { -p * p.log2() - (1.0 - p) * (1.0 - p).log2() }
    }

    /// Documented surrogate for secret-key rate per sifted bit.
    pub fn skr(qber: f64) -> f64 { (1.0 - 2.0 * h2(qber)).max(0.0) }

    /// The textbook numbers, for the golden test.
    pub fn golden() -> [(f64, f64); 4] {
        let b = bell_state();
        let ir = intercept_resend(&b);
        let d = super::channels::depolarize(&b, 0.1);
        let part = crate::mat::mix4(&b, &ir, 0.3);
        [(chsh(&b), qber(&b)), (chsh(&ir), qber(&ir)), (chsh(&d), qber(&d)), (chsh(&part), qber(&part))]
    }
}

pub mod rng {
    pub struct Rng { s: u64 }
    impl Rng {
        pub fn new(seed: u64) -> Self { Rng { s: seed ^ 0x9E37_79B9_7F4A_7C15 } }
        pub fn next_u64(&mut self) -> u64 {
            self.s = self.s.wrapping_add(0x9E37_79B9_7F4A_7C15);
            let mut z = self.s;
            z = (z ^ (z >> 30)).wrapping_mul(0xBF58_476D_1CE4_E5B9);
            z = (z ^ (z >> 27)).wrapping_mul(0x94D0_49BB_1331_11EB);
            z ^ (z >> 31)
        }
        pub fn f64(&mut self) -> f64 { (self.next_u64() >> 11) as f64 / (1u64 << 53) as f64 }
        pub fn range(&mut self, lo: f64, hi: f64) -> f64 { lo + (hi - lo) * self.f64() }
        pub fn normal(&mut self) -> f64 {
            let u1 = self.f64().max(1e-12);
            let u2 = self.f64();
            (-2.0 * u1.ln()).sqrt() * (2.0 * std::f64::consts::PI * u2).cos()
        }
    }
}

pub mod model;

pub use channels::*;
pub use cplx::C;
pub use mat::*;
pub use protocol::*;
pub use rng::Rng;