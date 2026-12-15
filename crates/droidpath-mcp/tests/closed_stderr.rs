//! An MCP client may close the server's stderr. Losing the log must not end the server.

use std::io::{BufRead, BufReader, Write};
use std::process::{Command, Stdio};

#[test]
fn server_answers_after_the_client_closes_stderr() {
    let home = std::env::temp_dir().join(format!("droidpath-closed-stderr-{}", std::process::id()));
    std::fs::create_dir_all(&home).unwrap();
    let mut child = Command::new(env!("CARGO_BIN_EXE_droidpath-mcp"))
        .args(["--stdio", "--daemon-port", "45999"])
        .env("HOME", &home)
        .env("DROIDPATH_ADB_PATH", "/usr/bin/false")
        .stdin(Stdio::piped())
        .stdout(Stdio::piped())
        .stderr(Stdio::piped())
        .spawn()
        .unwrap();
    drop(child.stderr.take());

    let mut stdin = child.stdin.take().unwrap();
    let mut lines = BufReader::new(child.stdout.take().unwrap()).lines();
    for id in 1..=2 {
        // A failed write shows up as a missing answer below.
        let _ = writeln!(
            stdin,
            r#"{{"jsonrpc":"2.0","id":{id},"method":"initialize","params":{{"protocolVersion":"2025-06-18","capabilities":{{}},"clientInfo":{{"name":"test","version":"1"}}}}}}"#
        );
        std::thread::sleep(std::time::Duration::from_millis(500));
        let answer = lines.next().expect("the server ended").unwrap();
        assert!(answer.contains(&format!("\"id\":{id}")), "{answer}");
    }
    drop(stdin);
    assert!(child.wait().unwrap().success());
    let _ = std::fs::remove_dir_all(&home);
}
