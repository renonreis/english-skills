//! What macOS has decided about the microphone (spec 0008).
//!
//! Reading it never prompts: the question itself comes from the web view's
//! `getUserMedia`. macOS keeps the answer, so the app stores none of its own.

use serde::Serialize;

/// The microphone permission as the window shows it.
#[derive(Clone, Copy, Debug, PartialEq, Eq, Serialize)]
#[serde(rename_all = "lowercase")]
// Off macOS only `Granted` is ever built (see `permission`).
#[cfg_attr(not(target_os = "macos"), allow(dead_code))]
pub enum MicPermission {
    /// macOS has not asked yet.
    Undetermined,
    /// The app may record.
    Granted,
    /// Turned off, or blocked by a device policy.
    Denied,
}

/// Ask macOS what it has decided for this app.
#[cfg(target_os = "macos")]
pub fn permission() -> MicPermission {
    use objc2_av_foundation::{AVAuthorizationStatus, AVCaptureDevice, AVMediaTypeAudio};

    // The constant is a framework global that is always set when AVFoundation is loaded.
    let Some(audio) = (unsafe { AVMediaTypeAudio }) else {
        return MicPermission::Undetermined;
    };
    match unsafe { AVCaptureDevice::authorizationStatusForMediaType(audio) } {
        AVAuthorizationStatus::Authorized => MicPermission::Granted,
        AVAuthorizationStatus::NotDetermined => MicPermission::Undetermined,
        _ => MicPermission::Denied,
    }
}

/// The app is macOS only; elsewhere (the Linux CI build) there is nothing to ask.
#[cfg(not(target_os = "macos"))]
pub fn permission() -> MicPermission {
    MicPermission::Granted
}
