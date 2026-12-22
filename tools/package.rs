//! Reproducible, application-only container for the pinned K11+ offline build.
//! Expects the verified lab image and its exact original component. No device I/O.
use std::{
    fs,
    io::Write,
    process::{Command, Stdio},
};
const SOURCE: &str = "fd17d853b5144c23d3ff2ec9bf58b1ec9f87da3451ecc94fee4264a1afea0059";
const LOCAL: &str = "f030cfbd5cdbec2cbd6ed81f15e16cd17d9bd3566dc3a020776282dc145a0348";
const LABEL: &str = "ota-app-K11Plus-LOCAL-retry-off-1.1.116.260508.img";

fn digest(tool: &str, data: &[u8]) -> String {
    let mut child = Command::new(tool)
        .stdin(Stdio::piped())
        .stdout(Stdio::piped())
        .spawn()
        .unwrap();
    child.stdin.take().unwrap().write_all(data).unwrap();
    let result = child.wait_with_output().unwrap();
    assert!(result.status.success());
    String::from_utf8(result.stdout)
        .unwrap()
        .split_whitespace()
        .next()
        .unwrap()
        .to_string()
}

fn package(payload: &[u8]) -> Vec<u8> {
    // The version must equal the application tree's VERSION. No version bump.
    let mut body = b"type=SY\nsector=app\nversion=1.1.116.260508\npackage_mode=1\nreserved1=0\nreserved2=0\nreserved3=0\nreserved4=0\nreserved5=0\n".to_vec();
    body.extend_from_slice(payload);
    let mut data = format!("hash={}\n", digest("md5sum", &body)).into_bytes();
    data.extend_from_slice(&body);
    data
}

fn main() {
    let stock = fs::read("stock.img").unwrap();
    let app = fs::read("K11-1.1.116-local-app-lab.sqfs").unwrap();
    assert_eq!(digest("sha256sum", &stock), SOURCE);
    assert_eq!(digest("sha256sum", &app), LOCAL);
    assert!(
        package(&stock[155..]) == stock,
        "reference round trip failed"
    );
    println!("Original application component reproduced byte for byte.");
    let local = package(&app);
    let mut output = fs::OpenOptions::new()
        .create_new(true)
        .write(true)
        .open(LABEL)
        .unwrap();
    output.write_all(&local).unwrap();
    output.sync_all().unwrap();
    println!("{}  {}", digest("sha256sum", &local), LABEL);
}
