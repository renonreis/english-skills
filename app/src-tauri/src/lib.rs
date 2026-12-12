mod bot;
mod keychain;
mod mic;

use std::sync::{Arc, Mutex};

use bot::{Bot, BotInfo, SharedBot};
use mic::MicPermission;
use tauri::{Manager, RunEvent, State};

/// Where the window finds the bot: port, per launch token, log file, or a start error.
#[tauri::command]
fn bot_info(bot: State<'_, SharedBot>) -> BotInfo {
    bot.lock().unwrap().info.clone()
}

/// Stop the bot if it is running and start a fresh one.
#[tauri::command]
fn restart_bot(bot: State<'_, SharedBot>) -> BotInfo {
    let mut bot = bot.lock().unwrap();
    bot.start();
    bot.info.clone()
}

/// Hand a fixed address to macOS to open.
fn open(address: &str) -> Result<(), String> {
    std::process::Command::new("/usr/bin/open")
        .arg(address)
        .spawn()
        .map(|_| ())
        .map_err(|e| e.to_string())
}

/// Open System Settings at Privacy & Security, Microphone (spec 0001, AC-4).
#[tauri::command]
fn open_mic_settings() -> Result<(), String> {
    open("x-apple.systempreferences:com.apple.preference.security?Privacy_Microphone")
}

/// Open Google AI Studio's API key page in the browser (spec 0008).
#[tauri::command]
fn open_key_page() -> Result<(), String> {
    open("https://aistudio.google.com/apikey")
}

/// What macOS has decided about the microphone, without asking (spec 0008).
#[tauri::command]
fn mic_permission() -> MicPermission {
    mic::permission()
}

/// Store the Gemini API key in the Keychain (spec 0008). Async, so a locked
/// Keychain asking for your password never freezes the window.
#[tauri::command]
async fn save_api_key(key: String) -> Result<(), String> {
    keychain::store(keychain::SERVICE, &key)
}

/// Append a line from the window's console to ui.log, beside bot.log.
#[tauri::command]
fn ui_log(line: String) {
    use std::io::Write;
    let path = bot::log_path().with_file_name("ui.log");
    if let Ok(mut f) = std::fs::OpenOptions::new()
        .create(true)
        .append(true)
        .open(path)
    {
        let _ = writeln!(f, "{line}");
    }
}

#[cfg_attr(mobile, tauri::mobile_entry_point)]
pub fn run() {
    let shared: SharedBot = Arc::new(Mutex::new(Bot::new()));
    shared.lock().unwrap().start();

    let app = tauri::Builder::default()
        .manage(shared.clone())
        .setup(|app| {
            bot::watch(
                app.handle().clone(),
                app.state::<SharedBot>().inner().clone(),
            );
            Ok(())
        })
        .invoke_handler(tauri::generate_handler![
            bot_info,
            restart_bot,
            open_mic_settings,
            open_key_page,
            mic_permission,
            save_api_key,
            ui_log
        ])
        .build(tauri::generate_context!())
        .expect("error while building the app");

    app.run(move |_handle, event| {
        // Cmd+Q, closing the last window, or any other exit: never leave the bot behind.
        if let RunEvent::Exit = event {
            shared.lock().unwrap().stop();
        }
    });
}
