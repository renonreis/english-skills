//! The voice bot as a child process (spec 0001, lifecycle).
//!
//! At launch: pick a free loopback port and a random token, spawn the bot's
//! venv python in its own process group, and send its output to a rotated log
//! file. On quit: SIGTERM the group, then SIGKILL after 3 s. The bot also exits
//! on its own when this process dies (it watches its parent pid).

use std::fs::{self, File, OpenOptions};
use std::io::Read;
use std::net::TcpListener;
use std::os::unix::process::CommandExt;
use std::path::PathBuf;
use std::process::{Child, Command, Stdio};
use std::sync::{Arc, Mutex};
use std::thread;
use std::time::{Duration, Instant};

use serde::{Deserialize, Serialize};
use tauri::{AppHandle, Emitter};

const LOG_MAX_BYTES: u64 = 5 * 1024 * 1024;
const LOG_KEEP: usize = 3;
const KILL_GRACE: Duration = Duration::from_secs(3);

#[derive(Deserialize)]
struct SetupConfig {
    repo: PathBuf,
    python: PathBuf,
    ollama: Option<PathBuf>,
    // Optional, so a config.toml from an older setup still loads.
    llm_model: Option<String>,
    stt_engine: Option<String>,
    tts_engine: Option<String>,
    tts_model: Option<String>,
    tts_voice: Option<String>,
    // Spike only (spike/gemini-live-app): "local" (default) or "gemini", and the key file path.
    chat_engine: Option<String>,
    gemini_key_file: Option<String>,
    gemini_voice: Option<String>,
}

/// Spike only: this build runs the bot of the checkout it was built from, so the
/// main checkout and any other English Skills app stay untouched.
const SPIKE_REPO: &str = concat!(env!("CARGO_MANIFEST_DIR"), "/../..");

/// What the window needs to reach the bot, or why it cannot.
#[derive(Clone, Serialize)]
pub struct BotInfo {
    pub port: u16,
    pub token: String,
    pub log_path: String,
    pub error: Option<String>,
}

pub struct Bot {
    child: Option<Child>,
    pub info: BotInfo,
}

pub type SharedBot = Arc<Mutex<Bot>>;

fn home() -> PathBuf {
    PathBuf::from(std::env::var("HOME").unwrap_or_else(|_| "/tmp".into()))
}

fn config_path() -> PathBuf {
    home().join("Library/Application Support/english-skills/config.toml")
}

pub fn log_path() -> PathBuf {
    home().join("Library/Logs/english-skills/bot-spike.log")
}

fn free_port() -> std::io::Result<u16> {
    Ok(TcpListener::bind("127.0.0.1:0")?.local_addr()?.port())
}

fn random_token() -> std::io::Result<String> {
    let mut bytes = [0u8; 32];
    File::open("/dev/urandom")?.read_exact(&mut bytes)?;
    Ok(bytes.iter().map(|b| format!("{b:02x}")).collect())
}

/// Keep bot.log under 5 MB: shift bot.log -> bot.log.1 -> bot.log.2 at spawn.
fn rotate_log(path: &PathBuf) {
    let too_big = fs::metadata(path)
        .map(|m| m.len() > LOG_MAX_BYTES)
        .unwrap_or(false);
    if !too_big {
        return;
    }
    for i in (1..LOG_KEEP).rev() {
        let from = path.with_extension(format!("log.{i}"));
        let to = path.with_extension(format!("log.{}", i + 1));
        let _ = fs::rename(from, to);
    }
    let _ = fs::rename(path, path.with_extension("log.1"));
}

fn read_setup() -> Result<SetupConfig, String> {
    let path = config_path();
    let text = fs::read_to_string(&path).map_err(|_| {
        format!(
            "Setup has not run: {} is missing. Run scripts/setup.",
            path.display()
        )
    })?;
    toml::from_str(&text).map_err(|e| format!("{} is not valid: {e}", path.display()))
}

impl Bot {
    pub fn new() -> Self {
        Bot {
            child: None,
            info: BotInfo {
                port: 0,
                token: String::new(),
                log_path: log_path().display().to_string(),
                error: None,
            },
        }
    }

    /// Spawn the bot; on failure the reason lands in `info.error` for the window.
    pub fn start(&mut self) {
        self.stop();
        self.info.error = None;
        if let Err(e) = self.try_start() {
            self.info.error = Some(e);
        }
    }

    fn try_start(&mut self) -> Result<(), String> {
        let setup = read_setup()?;
        let port = free_port().map_err(|e| format!("No free local port: {e}"))?;
        let token = random_token().map_err(|e| format!("Could not make a token: {e}"))?;

        let log = log_path();
        fs::create_dir_all(log.parent().unwrap()).map_err(|e| e.to_string())?;
        rotate_log(&log);
        let out = OpenOptions::new()
            .create(true)
            .append(true)
            .open(&log)
            .map_err(|e| e.to_string())?;
        let err = out.try_clone().map_err(|e| e.to_string())?;

        let _ = (&setup.repo, &setup.python);
        let repo = PathBuf::from(SPIKE_REPO);
        let python = repo.join("bot/.venv/bin/python");
        let mut cmd = Command::new(&python);
        cmd.args(["-m", "tutor_bot"])
            .current_dir(repo.join("bot"))
            .env("BOT_PORT", port.to_string())
            .env("BOT_TOKEN", &token)
            .env("BOT_PARENT_PID", std::process::id().to_string())
            .env("HF_HUB_OFFLINE", "1")
            .stdin(Stdio::null())
            .stdout(out)
            .stderr(err)
            // Its own process group, so quitting kills the bot and anything it started.
            .process_group(0);
        // The engines and models setup downloaded; an app opened from Finder
        // inherits none of your terminal's variables (spec 0001, value sourcing).
        for (var, value) in [
            ("LLM_MODEL", setup.llm_model),
            ("STT_ENGINE", setup.stt_engine),
            ("TTS_ENGINE", setup.tts_engine),
            ("TTS_MODEL", setup.tts_model),
            ("TTS_VOICE", setup.tts_voice),
            ("CHAT_ENGINE", setup.chat_engine),
            ("GEMINI_KEY_FILE", setup.gemini_key_file),
            ("GEMINI_VOICE", setup.gemini_voice),
        ] {
            if let Some(value) = value.filter(|v| !v.is_empty()) {
                cmd.env(var, value);
            }
        }
        // The bot runs its own private Ollama server from this binary (spec 0001).
        if let Some(ollama) = setup.ollama.filter(|p| !p.as_os_str().is_empty()) {
            cmd.env("OLLAMA_BIN", ollama);
        }
        let child = cmd
            .spawn()
            .map_err(|e| format!("Could not start the bot ({}): {e}", python.display()))?;

        self.info.port = port;
        self.info.token = token;
        self.child = Some(child);
        Ok(())
    }

    /// SIGTERM the bot's process group, then SIGKILL after the grace period.
    pub fn stop(&mut self) {
        let Some(mut child) = self.child.take() else {
            return;
        };
        let pgid = child.id() as libc::pid_t;
        unsafe { libc::killpg(pgid, libc::SIGTERM) };
        let deadline = Instant::now() + KILL_GRACE;
        while Instant::now() < deadline {
            if let Ok(Some(_)) = child.try_wait() {
                return;
            }
            thread::sleep(Duration::from_millis(100));
        }
        unsafe { libc::killpg(pgid, libc::SIGKILL) };
        let _ = child.wait();
    }

    /// The exit code if the bot has exited on its own.
    fn exited(&mut self) -> Option<i32> {
        match self.child.as_mut()?.try_wait() {
            Ok(Some(status)) => {
                self.child = None;
                Some(status.code().unwrap_or(-1))
            }
            _ => None,
        }
    }
}

/// Tell the window when the bot exits unexpectedly (spec 0001, AC-1).
pub fn watch(app: AppHandle, bot: SharedBot) {
    thread::spawn(move || {
        loop {
            thread::sleep(Duration::from_millis(500));
            let code = bot.lock().unwrap().exited();
            if let Some(code) = code {
                let _ = app.emit("bot-exited", code);
            }
        }
    });
}
