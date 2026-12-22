//! Offline application filesystem build for one K11+ 1.1.116 controller.
//! Operates on a SquashFS pseudo-file export. No updater or hardware I/O.
use std::{
    env, fs,
    io::Write,
    process::{Command, Stdio},
};

const NAME: &str = "opt/wlab/sweepbot/lib/control_center/control_center_runner";
const STOCK: &str = "302988b28aaa68395662693c211752eb1c149fa3ef7844dc12332d959723a2dc";
const DATA: &[u8] = b"# START OF DATA - DO NOT MODIFY\n#\n";

fn sha256(bytes: &[u8]) -> String {
    let mut child = Command::new("sha256sum")
        .stdin(Stdio::piped())
        .stdout(Stdio::piped())
        .spawn()
        .expect("sha256sum");
    child.stdin.take().unwrap().write_all(bytes).unwrap();
    let result = child.wait_with_output().unwrap();
    assert!(result.status.success());
    String::from_utf8(result.stdout)
        .unwrap()
        .split_whitespace()
        .next()
        .unwrap()
        .to_owned()
}

fn main() {
    let args: Vec<_> = env::args_os().collect();
    assert_eq!(
        args.len(),
        3,
        "expected stock pseudo-file and a new output path"
    );
    let mut input = fs::read(&args[1]).expect("read stock export");
    let end = input
        .windows(DATA.len())
        .position(|v| v == DATA)
        .expect("data section");
    let meta = std::str::from_utf8(&input[..end]).expect("file table");
    let mut entries = meta
        .lines()
        .filter(|s| s.split_whitespace().next() == Some(NAME));
    let entry: Vec<_> = entries.next().unwrap().split_whitespace().collect();
    assert!(entries.next().is_none());
    assert_eq!(entry[1], "R");
    assert_eq!(entry[6], "8736408");
    let offset = end + DATA.len() + entry[7].parse::<usize>().unwrap();
    let runner = &mut input[offset..offset + 8_736_408];
    assert_eq!(sha256(runner), STOCK, "unsupported controller");
    // Match the exact existing cancel operation used by on_Cloud_connected
    // and startNetConfig. Only select that operation on the Wi-Fi retry timer.
    let cancel = runner[0x36dd40..0x36dd44].to_vec();
    assert_eq!(cancel, [0x21, 0x08, 0x40, 0xf9]);
    assert_eq!(runner[0x35ff28..0x35ff2c], cancel);
    let expected = [
        0x60, 0xb6, 0x40, 0xf9, 0x01, 0x00, 0x40, 0xf9, 0x21, 0x04, 0x40, 0xf9, 0x20, 0x00, 0x3f,
        0xd6,
    ];
    for start in [0x35fad4, 0x366620] {
        assert_eq!(&runner[start..start + 16], &expected);
        runner[start + 8..start + 12].copy_from_slice(&cancel);
    }
    println!("Local controller SHA256 {}", sha256(runner));
    let mut out = fs::OpenOptions::new()
        .create_new(true)
        .write(true)
        .open(&args[2])
        .unwrap();
    out.write_all(&input).unwrap();
    out.sync_all().unwrap();
}
