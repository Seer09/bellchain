use qcore::model::{generate, preset};
use qcore::protocol::golden;
use std::fs::File;
use std::io::{BufWriter, Write};
use std::time::Instant;

fn arg<'a>(args: &'a [String], key: &str) -> Option<&'a str> {
    args.iter().position(|a| a == key).and_then(|i| args.get(i + 1)).map(|s| s.as_str())
}

fn main() {
    let args: Vec<String> = std::env::args().collect();
    match args.get(1).map(|s| s.as_str()) {
        Some("golden") => {
            let names = ["clean", "intercept-resend", "depolarising 0.1", "partial IR 0.3"];
            for (n, (s, q)) in names.iter().zip(golden()) {
                println!("{:<20} S = {:.6}  QBER = {:.6}", n, s, q);
            }
        }
        Some("gen") => {
            let name = arg(&args, "--scenario").unwrap_or("S1");
            let scn = match preset(name) {
                Some(s) => s,
                None => { eprintln!("unknown scenario {name}"); std::process::exit(2); }
            };
            let sessions: u32 = arg(&args, "--sessions").and_then(|s| s.parse().ok()).unwrap_or(1000);
            let seed: u64 = arg(&args, "--seed").and_then(|s| s.parse().ok()).unwrap_or(7);
            let out = arg(&args, "--out").unwrap_or("bellchain/data/sessions.jsonl");

            let start = Instant::now();
            let rows = generate(&scn, sessions, seed);
            let gen_ms = start.elapsed().as_secs_f64() * 1000.0;

            if let Some(parent) = std::path::Path::new(out).parent() {
                let _ = std::fs::create_dir_all(parent);
            }
            let f = File::create(out).expect("cannot create output");
            let mut w = BufWriter::new(f);
            for row in &rows {
                serde_json::to_writer(&mut w, row).expect("serialise");
                w.write_all(b"\n").expect("write");
            }
            w.flush().expect("flush");

            let mut counts = [0u32; 4];
            for r in &rows { counts[r.oracle as usize] += 1; }
            eprintln!(
                "{} rows in {:.1} ms ({:.0}/s) | accept {} harden {} abort {} quarantine {} | out {}",
                rows.len(),
                gen_ms,
                rows.len() as f64 / (gen_ms / 1000.0).max(1e-9),
                counts[0], counts[1], counts[2], counts[3],
                out
            );
        }
        _ => eprintln!("usage: qcore golden | qcore gen --scenario S1..S6 --sessions N --seed N --out PATH"),
    }
}