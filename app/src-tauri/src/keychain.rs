//! Stores the Gemini API key in the macOS login Keychain (spec 0008).
//!
//! The same item `scripts/setup` writes and the bot reads (spec 0004). The key
//! goes to `/usr/bin/security -i` on its input, never in an argument, the
//! environment, or a file, and `security`'s output is discarded so no error can
//! carry it. `security` owns the item, so the bot reads it without a prompt.

use std::io::Write;
use std::process::{Command, Stdio};

/// The Keychain service of the key the bot reads.
pub const SERVICE: &str = "english-skills";
const ACCOUNT: &str = "gemini_api_key";
const LABEL: &str = "English Skills Gemini API key";
const SECURITY: &str = "/usr/bin/security";
const KEY_LENGTH: std::ops::RangeInclusive<usize> = 20..=512;

const NOT_A_KEY: &str =
    "That does not look like an API key. Copy the whole key and paste it again.";

/// The line `security -i` runs to store `key`, or why the text cannot be a key.
///
/// Only letters, digits, `_`, `-`, and `.` pass, so pasted text can never add
/// a second command or another option.
fn add_command(service: &str, key: &str) -> Result<String, String> {
    let key = key.trim();
    let safe = |b: u8| b.is_ascii_alphanumeric() || matches!(b, b'_' | b'-' | b'.');
    if !KEY_LENGTH.contains(&key.len()) || !key.bytes().all(safe) {
        return Err(NOT_A_KEY.into());
    }
    Ok(format!(
        "add-generic-password -U -s {service} -a {ACCOUNT} -l \"{LABEL}\" -w {key}\n"
    ))
}

/// Add or replace the key under `service`; the error is a line safe to show.
pub fn store(service: &str, key: &str) -> Result<(), String> {
    let line = add_command(service, key)?;
    let failed = |why: String| format!("The Keychain did not save the key ({why}).");
    let mut child = Command::new(SECURITY)
        .arg("-i")
        .stdin(Stdio::piped())
        .stdout(Stdio::null())
        .stderr(Stdio::null())
        .spawn()
        .map_err(|e| failed(e.to_string()))?;
    // Dropping the pipe closes it: `security` runs the line and exits with its status.
    let written = match child.stdin.take() {
        Some(mut stdin) => stdin.write_all(line.as_bytes()),
        None => Err(std::io::ErrorKind::BrokenPipe.into()),
    };
    let status = child.wait().map_err(|e| failed(e.to_string()))?;
    written.map_err(|e| failed(e.to_string()))?;
    if status.success() {
        Ok(())
    } else {
        Err(failed(format!("security: {status}")))
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    const FAKE: &str = "FAKE.key-one_000000000000000";

    #[test]
    fn builds_the_add_command_from_a_trimmed_key() {
        let line = add_command("svc", &format!("  {FAKE}\n")).unwrap();
        assert_eq!(
            line,
            format!(
                "add-generic-password -U -s svc -a gemini_api_key -l \"English Skills Gemini API key\" -w {FAKE}\n"
            )
        );
    }

    #[test]
    fn refuses_text_that_could_change_the_command() {
        let long = "k".repeat(513);
        for bad in [
            "",
            "   ",
            "tooshort",
            "has a space inside it 000000000",
            "two\nlines-of-text-0000000000",
            "quote\"in-the-key-000000000000",
            "back\\slash-in-the-key-000000000",
            "non-ascii-chave-ção-00000000000",
            long.as_str(),
        ] {
            assert_eq!(
                add_command("svc", bad),
                Err(NOT_A_KEY.to_string()),
                "{bad:?}"
            );
        }
    }

    /// Writes to the real login Keychain, under a service only this test uses.
    #[test]
    #[cfg(target_os = "macos")]
    #[ignore = "writes to the login Keychain: run with -- --ignored"]
    fn stores_and_replaces_the_key_under_a_test_service() {
        const TEST_SERVICE: &str = "english-skills-test";
        assert_ne!(TEST_SERVICE, SERVICE);
        let item = ["-s", TEST_SERVICE, "-a", ACCOUNT];
        let read = || {
            let out = Command::new(SECURITY)
                .arg("find-generic-password")
                .args(item)
                .arg("-w")
                .output()
                .unwrap();
            String::from_utf8(out.stdout).unwrap().trim().to_string()
        };
        store(TEST_SERVICE, FAKE).unwrap();
        let first = read();
        let second = store(TEST_SERVICE, "FAKE-key-two-111111111111111");
        let replaced = read();
        Command::new(SECURITY)
            .arg("delete-generic-password")
            .args(item)
            .stdout(Stdio::null())
            .stderr(Stdio::null())
            .status()
            .unwrap();
        assert_eq!(first, FAKE);
        assert_eq!(second, Ok(()));
        assert_eq!(replaced, "FAKE-key-two-111111111111111");
    }
}
