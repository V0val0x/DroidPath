pub mod usb;
pub mod wire;

pub use usb::{
    AdbDeviceBanner, AdbRsaKey, AdbUsbClient, AdbUsbCommand, AdbUsbError, AdbUsbPacket,
    AdbUsbSession, UsbAdbDeviceInfo, UsbBulkTransport,
};
pub use wire::{AdbServerTarget, AdbWireClient, AdbWireError};

use std::net::SocketAddr;
use std::path::{Path, PathBuf};
use std::process::Stdio;
use std::sync::atomic::{AtomicBool, Ordering};
use std::sync::Arc;
use std::time::Duration;

use async_trait::async_trait;
use serde::{Deserialize, Serialize};
use thiserror::Error;
use tokio::process::Command;
use tokio::sync::{Mutex, RwLock};

use crate::input::NaturalSwipe;
use crate::router::{MacroActionExecutor, PathDeviationError};
use crate::spatial_graph::{AttributedUIAction, UIActionKind};
use crate::transport::{DaemonClientError, DaemonTcpClient};

#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
pub struct DroidPathDevice {
    pub serial: String,
    pub model: String,
    pub is_wireless: bool,
}

/// What typing did to the text that was already in the field.
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum TypedText {
    Replaced,
    Appended,
    AtCursor,
}

#[derive(Debug, Error)]
pub enum DroidPathAdbError {
    #[error("ADB executable not found. Install android-platform-tools or set ANDROID_HOME / DROIDPATH_ADB_PATH.")]
    BinaryNotFound,
    #[error("Invalid ADB device serial '{0}'.")]
    InvalidSerial(String),
    #[error("ADB failed (exit {exit_code}): {stderr}")]
    CommandFailed { exit_code: i32, stderr: String },
    #[error("ADB command timed out after {seconds:.1}s.")]
    TimedOut { seconds: f64 },
    #[error("The phone did not confirm the input in time, and it may still have happened. Read the screen before you repeat it.")]
    Unconfirmed,
    #[error("The field was not cleared: the on-device daemon is not connected, is too old, or the field refused it.")]
    ClearTextUnavailable,
    #[error("IO error executing ADB: {0}")]
    Io(#[from] std::io::Error),
}

/// Cross-platform zero-dependency ADB runner (Windows, macOS, Linux).
///
/// Auto-selects the fastest available transport in order:
/// 1. Native TCP wire protocol to the local ADB server (`127.0.0.1:5037`)
/// 2. Direct pure-Rust USB bulk transport (`nusb`) when `adb server` isn't running
/// 3. External `adb` CLI subprocess fallback when an explicit binary path is pinned
///    or a command requires the CLI.
#[derive(Debug, Clone)]
pub struct DroidPathAdbRunner {
    cached_adb_path: Arc<Mutex<Option<PathBuf>>>,
    wire_client: Option<AdbWireClient>,
    usb_client: Option<AdbUsbClient>,
    disabled: Arc<AtomicBool>,
}

impl Default for DroidPathAdbRunner {
    fn default() -> Self {
        Self::new(None)
    }
}

impl DroidPathAdbRunner {
    pub fn new(adb_path: Option<PathBuf>) -> Self {
        let (wire_client, usb_client) = if adb_path.is_none() {
            (Some(AdbWireClient::new()), Some(AdbUsbClient::new()))
        } else {
            (None, None)
        };
        Self {
            cached_adb_path: Arc::new(Mutex::new(adb_path)),
            wire_client,
            usb_client,
            disabled: Arc::new(AtomicBool::new(false)),
        }
    }

    /// Creates a runner pinned to a specific ADB TCP wire server address,
    /// with optional CLI binary fallback when the wire server is unavailable.
    pub fn with_wire_server(addr: SocketAddr, fallback_adb_path: Option<PathBuf>) -> Self {
        Self {
            cached_adb_path: Arc::new(Mutex::new(fallback_adb_path)),
            wire_client: Some(AdbWireClient::with_socket_addr(addr)),
            usb_client: None,
            disabled: Arc::new(AtomicBool::new(false)),
        }
    }

    pub fn validate_serial(serial: &str) -> bool {
        let trimmed = serial.trim();
        if trimmed.is_empty() || trimmed.len() > 128 || trimmed.starts_with('-') {
            return false;
        }
        trimmed
            .chars()
            .all(|c| c.is_ascii_alphanumeric() || matches!(c, '.' | ':' | '_' | '-'))
    }

    pub fn validate_package_name(package_name: &str) -> bool {
        let trimmed = package_name.trim();
        if trimmed.is_empty()
            || trimmed.len() > 255
            || trimmed.starts_with('-')
            || trimmed.starts_with('.')
            || trimmed.ends_with('.')
            || !trimmed.contains('.')
        {
            return false;
        }
        trimmed
            .chars()
            .all(|c| c.is_ascii_alphanumeric() || matches!(c, '.' | '_'))
    }

    /// Safely single-quotes an arbitrary string for POSIX `/system/bin/sh` (Android `adb shell`),
    /// stripping NUL bytes so no metacharacter (`;`, `|`, `&`, `$()`, backticks, redirects) can execute.
    pub fn shell_quote(value: &str) -> String {
        let sanitized = value.replace('\0', "");
        format!("'{}'", sanitized.replace('\'', "'\\''"))
    }

    pub fn resolve_adb_path() -> Option<PathBuf> {
        let binary_name = if cfg!(windows) { "adb.exe" } else { "adb" };
        let mut candidates: Vec<PathBuf> = Vec::new();

        if let Ok(explicit) = std::env::var("DROIDPATH_ADB_PATH") {
            if !explicit.is_empty() {
                candidates.push(PathBuf::from(explicit));
            }
        }
        if let Ok(android_home) = std::env::var("ANDROID_HOME") {
            if !android_home.is_empty() {
                candidates.push(
                    PathBuf::from(android_home)
                        .join("platform-tools")
                        .join(binary_name),
                );
            }
        }
        if let Ok(sdk_root) = std::env::var("ANDROID_SDK_ROOT") {
            if !sdk_root.is_empty() {
                candidates.push(
                    PathBuf::from(sdk_root)
                        .join("platform-tools")
                        .join(binary_name),
                );
            }
        }

        if cfg!(windows) {
            if let Ok(local_app_data) = std::env::var("LOCALAPPDATA") {
                candidates.push(
                    PathBuf::from(local_app_data)
                        .join("Android")
                        .join("Sdk")
                        .join("platform-tools")
                        .join("adb.exe"),
                );
            }
            if let Some(home) = dirs::home_dir() {
                candidates.push(
                    home.join("AppData")
                        .join("Local")
                        .join("Android")
                        .join("Sdk")
                        .join("platform-tools")
                        .join("adb.exe"),
                );
                candidates.push(home.join("scoop").join("shims").join("adb.exe"));
            }
            candidates.push(PathBuf::from(r"C:\platform-tools\adb.exe"));
        } else if cfg!(target_os = "macos") {
            if let Some(home) = dirs::home_dir() {
                candidates.push(
                    home.join("Library")
                        .join("Android")
                        .join("sdk")
                        .join("platform-tools")
                        .join("adb"),
                );
            }
            candidates.push(PathBuf::from("/opt/homebrew/bin/adb"));
            candidates.push(PathBuf::from("/usr/local/bin/adb"));
            candidates.push(PathBuf::from(
                "/Applications/AndOnMac.app/Contents/Resources/bin/adb",
            ));
        } else {
            if let Some(home) = dirs::home_dir() {
                candidates.push(
                    home.join("Android")
                        .join("Sdk")
                        .join("platform-tools")
                        .join("adb"),
                );
            }
            candidates.push(PathBuf::from("/usr/bin/adb"));
            candidates.push(PathBuf::from("/usr/local/bin/adb"));
        }

        if let Some(path_os) = std::env::var_os("PATH") {
            for dir in std::env::split_paths(&path_os) {
                candidates.push(dir.join(binary_name));
            }
        }

        candidates.into_iter().find(|p| Self::is_executable(p))
    }

    fn is_executable(path: &Path) -> bool {
        let Ok(meta) = std::fs::metadata(path) else {
            return false;
        };
        if !meta.is_file() {
            return false;
        }
        #[cfg(unix)]
        {
            use std::os::unix::fs::PermissionsExt;
            (meta.permissions().mode() & 0o111) != 0
        }
        #[cfg(not(unix))]
        {
            true
        }
    }

    pub async fn adb_binary_path(&self) -> Result<PathBuf, DroidPathAdbError> {
        let mut guard = self.cached_adb_path.lock().await;
        if let Some(ref p) = *guard {
            if Self::is_executable(p) {
                return Ok(p.clone());
            }
        }
        let resolved = Self::resolve_adb_path().ok_or(DroidPathAdbError::BinaryNotFound)?;
        *guard = Some(resolved.clone());
        Ok(resolved)
    }

    /// Hard-block all local ADB dispatch (used by relay mode).
    pub fn set_disabled(&self, disabled: bool) {
        self.disabled.store(disabled, Ordering::Relaxed);
    }

    pub async fn execute_bytes(
        &self,
        arguments: &[&str],
        timeout_secs: f64,
    ) -> Result<Vec<u8>, DroidPathAdbError> {
        if self.disabled.load(Ordering::Relaxed) {
            return Err(DroidPathAdbError::Io(std::io::Error::new(
                std::io::ErrorKind::Unsupported,
                "local adb dispatch is disabled in relay mode",
            )));
        }
        if let Some(ref wire) = self.wire_client {
            let env_adb_pinned = !wire.has_explicit_target()
                && std::env::var("DROIDPATH_ADB_PATH")
                    .ok()
                    .is_some_and(|v| !v.trim().is_empty());
            if !env_adb_pinned {
                let env_socket = Self::configured_server_socket();
                match wire
                    .execute_args(arguments, env_socket.as_deref(), timeout_secs)
                    .await
                {
                    Ok(bytes) => return Ok(bytes),
                    Err(err) if !err.should_fallback_to_cli() => {
                        return Err(err.into_adb_error());
                    }
                    Err(_) => {
                        // ADB server unavailable or command not supported on wire; try direct USB
                        // transport (nusb) when no explicit remote ADB_SERVER_SOCKET is set.
                        let usb_disabled = std::env::var("DROIDPATH_DISABLE_USB_ADB")
                            .ok()
                            .is_some_and(|v| v.trim() == "1");
                        if env_socket.is_none() && !usb_disabled {
                            if let Some(ref usb) = self.usb_client {
                                match usb.execute_args(arguments, timeout_secs).await {
                                    Ok(bytes) => return Ok(bytes),
                                    Err(err) if !err.should_fallback_to_cli() => {
                                        return Err(err.into_adb_error());
                                    }
                                    Err(_) => {}
                                }
                            }
                        }
                    }
                }
            }
        }
        let adb_path = self.adb_binary_path().await?;
        let mut cmd = Command::new(&adb_path);
        if let Some(socket) = Self::configured_server_socket() {
            cmd.env("ADB_SERVER_SOCKET", &socket);
        }
        cmd.args(arguments)
            .stdin(Stdio::null())
            .stdout(Stdio::piped())
            .stderr(Stdio::piped())
            .kill_on_drop(true);

        #[cfg(windows)]
        {
            const CREATE_NO_WINDOW: u32 = 0x0800_0000;
            cmd.creation_flags(CREATE_NO_WINDOW);
        }

        let child = cmd.spawn()?;
        let timeout = Duration::from_secs_f64(timeout_secs.max(0.2));
        let output = match tokio::time::timeout(timeout, child.wait_with_output()).await {
            Ok(res) => res?,
            Err(_) => {
                return Err(DroidPathAdbError::TimedOut {
                    seconds: timeout_secs,
                });
            }
        };

        if !output.status.success() {
            let exit_code = output.status.code().unwrap_or(-1);
            let stderr = String::from_utf8_lossy(&output.stderr).trim().to_string();
            return Err(DroidPathAdbError::CommandFailed { exit_code, stderr });
        }

        Ok(output.stdout)
    }

    pub async fn execute(
        &self,
        arguments: &[&str],
        timeout_secs: f64,
    ) -> Result<String, DroidPathAdbError> {
        let bytes = self.execute_bytes(arguments, timeout_secs).await?;
        Ok(String::from_utf8_lossy(&bytes).into_owned())
    }

    pub fn configured_server_socket() -> Option<String> {
        std::env::var("ADB_SERVER_SOCKET")
            .ok()
            .or_else(|| std::env::var("DROIDPATH_ADB_SERVER_SOCKET").ok())
            .map(|s| s.trim().to_string())
            .filter(|s| !s.is_empty())
    }

    /// Allocates a guaranteed free loopback TCP port on `127.0.0.1` for parallel headless
    /// emulator fleets so multiple `android-daemon` forwards never collide on `:27189`.
    pub fn allocate_ephemeral_port() -> std::io::Result<u16> {
        let listener = std::net::TcpListener::bind(("127.0.0.1", 0))?;
        Ok(listener.local_addr()?.port())
    }

    /// Waits for `sys.boot_completed=1` on a target Android device or headless emulator.
    pub async fn wait_for_boot_completed(
        &self,
        serial: &str,
        timeout_secs: f64,
    ) -> Result<(), DroidPathAdbError> {
        if !Self::validate_serial(serial) {
            return Err(DroidPathAdbError::InvalidSerial(serial.to_string()));
        }
        let deadline = tokio::time::Instant::now() + Duration::from_secs_f64(timeout_secs.max(1.0));
        loop {
            if let Ok(out) = self
                .execute(
                    &["-s", serial, "shell", "getprop", "sys.boot_completed"],
                    3.0,
                )
                .await
            {
                if out.trim() == "1" {
                    return Ok(());
                }
            }
            if tokio::time::Instant::now() >= deadline {
                return Err(DroidPathAdbError::TimedOut {
                    seconds: timeout_secs,
                });
            }
            tokio::time::sleep(Duration::from_millis(500)).await;
        }
    }

    pub async fn list_devices(&self) -> Result<Vec<DroidPathDevice>, DroidPathAdbError> {
        let output = self.execute(&["devices", "-l"], 4.0).await?;
        Ok(Self::parse_devices_output(&output))
    }

    pub fn parse_devices_output(output: &str) -> Vec<DroidPathDevice> {
        let mut devices = Vec::new();
        for raw_line in output.lines() {
            let line = raw_line.trim();
            if line.is_empty() || line.starts_with("List of devices") || line.starts_with('*') {
                continue;
            }
            let parts: Vec<&str> = line.split_whitespace().collect();
            if parts.len() < 2 || parts[1] != "device" {
                continue;
            }
            let serial = parts[0];
            if !Self::validate_serial(serial) {
                continue;
            }
            let model = parts
                .iter()
                .find_map(|p| p.strip_prefix("model:"))
                .map(|m| m.replace('_', " "))
                .unwrap_or_else(|| serial.to_string());
            let is_wireless = serial.contains(':') || serial.contains("_adb-tls-connect");
            devices.push(DroidPathDevice {
                serial: serial.to_string(),
                model,
                is_wireless,
            });
        }
        devices
    }

    pub async fn resolve_target_serial(
        &self,
        requested: Option<&str>,
    ) -> Result<String, DroidPathAdbError> {
        if let Some(req) = requested.map(str::trim).filter(|s| !s.is_empty()) {
            if !Self::validate_serial(req) {
                return Err(DroidPathAdbError::InvalidSerial(req.to_string()));
            }
            return Ok(req.to_string());
        }
        let devices = self.list_devices().await?;
        devices.into_iter().next().map(|d| d.serial).ok_or_else(|| {
            DroidPathAdbError::CommandFailed {
                exit_code: 1,
                stderr: "No authorized Android devices found via adb devices.".to_string(),
            }
        })
    }

    pub fn build_safe_type_text_command(raw_text: &str) -> (bool, String) {
        let sanitized = raw_text.replace('\0', "");
        let is_simple_ascii = sanitized
            .chars()
            .all(|c| c.is_ascii() && (c as u32) >= 0x20 && (c as u32) != 0x7F);
        if is_simple_ascii {
            let space_encoded = sanitized.replace(' ', "%s");
            (false, Self::shell_quote(&space_encoded))
        } else {
            (true, Self::shell_quote(&sanitized))
        }
    }

    pub fn resolve_key_code(raw: &str) -> Option<String> {
        let trimmed_upper = raw.trim().to_uppercase();
        let trimmed = trimmed_upper
            .strip_prefix("KEYCODE_")
            .unwrap_or(&trimmed_upper);
        if trimmed.is_empty() {
            return None;
        }
        if trimmed.chars().all(|c| c.is_ascii_digit()) {
            // "066" is ENTER for Android, so it must be "66" for the safety checks.
            return trimmed.parse::<u32>().ok().map(|code| code.to_string());
        }
        let mapped = match trimmed {
            "BACK" => "4",
            "HOME" => "3",
            "RECENTS" | "APP_SWITCH" => "187",
            "ENTER" => "66",
            "DELETE" => "67",
            "VOLUME_UP" => "24",
            "VOLUME_DOWN" => "25",
            "POWER" => "26",
            "WAKEUP" => "224",
            "NOTIFICATION" => "83",
            "PASTE" => "279",
            "TAB" => "61",
            "SPACE" => "62",
            "ESCAPE" => "111",
            "MENU" => "82",
            "DPAD_UP" => "19",
            "DPAD_DOWN" => "20",
            "DPAD_LEFT" => "21",
            "DPAD_RIGHT" => "22",
            "DPAD_CENTER" => "23",
            "PAGE_UP" => "92",
            "PAGE_DOWN" => "93",
            "MOVE_HOME" => "122",
            "MOVE_END" => "123",
            _ => return None,
        };
        Some(mapped.to_string())
    }
}

pub struct DroidPathActionExecutor {
    adb_runner: DroidPathAdbRunner,
    daemon_client: Option<Arc<DaemonTcpClient>>,
    daemon_active_serial: Option<Arc<RwLock<Option<String>>>>,
}

impl DroidPathActionExecutor {
    pub const DEFAULT_DAEMON_SWIPE_DURATION_MS: i32 = 145;
    pub const DEFAULT_ZERO_FLING_HOLD_MS: i32 = 25;

    pub fn new(adb_runner: DroidPathAdbRunner) -> Self {
        Self {
            adb_runner,
            daemon_client: None,
            daemon_active_serial: None,
        }
    }

    pub fn with_daemon(
        adb_runner: DroidPathAdbRunner,
        daemon_client: Arc<DaemonTcpClient>,
        daemon_active_serial: Option<Arc<RwLock<Option<String>>>>,
    ) -> Self {
        Self {
            adb_runner,
            daemon_client: Some(daemon_client),
            daemon_active_serial,
        }
    }

    /// Whether the daemon carried out an input, so that adb is not needed.
    /// A timeout is neither yes nor no: sending the input again through adb
    /// could tap or type twice.
    fn daemon_did<T>(result: Result<T, DaemonClientError>) -> Result<bool, DroidPathAdbError> {
        match result {
            Ok(_) => Ok(true),
            Err(DaemonClientError::InputTimeout) => Err(DroidPathAdbError::Unconfirmed),
            Err(_) => Ok(false),
        }
    }

    async fn daemon_client_for_serial(&self, serial: &str) -> Option<&Arc<DaemonTcpClient>> {
        let client = self.daemon_client.as_ref()?;
        if let Some(ref active_serial) = self.daemon_active_serial {
            let guard = active_serial.read().await;
            if let Some(ref bound) = *guard {
                if !bound.is_empty() && bound != serial {
                    return None;
                }
            }
        }
        if client.supports_native_input().await {
            Some(client)
        } else {
            None
        }
    }

    pub async fn dispatch_tap(
        &self,
        serial: &str,
        x: i32,
        y: i32,
    ) -> Result<(), DroidPathAdbError> {
        if let Some(client) = self.daemon_client_for_serial(serial).await {
            if Self::daemon_did(client.inject_tap(x, y).await)? {
                return Ok(());
            }
        }
        let xs = x.to_string();
        let ys = y.to_string();
        self.adb_runner
            .execute(&["-s", serial, "shell", "input", "tap", &xs, &ys], 5.0)
            .await?;
        Ok(())
    }

    /// Long-press at (x, y) for `duration_ms`, implemented as a zero-length
    /// swipe (the same gesture the system uses for a long press): through the
    /// daemon when it is connected, otherwise `adb shell input swipe`.
    pub async fn dispatch_long_press(
        &self,
        serial: &str,
        x: i32,
        y: i32,
        duration_ms: u32,
    ) -> Result<(), DroidPathAdbError> {
        // The daemon injects the same zero-length swipe, so a long press also
        // works over the relay bridge where there is no local adb.
        if let Some(client) = self.daemon_client_for_serial(serial).await {
            let daemon_dur = (duration_ms.min(5000) as i32).clamp(20, 5000);
            if Self::daemon_did(client.inject_swipe(x, y, x, y, daemon_dur, 0).await)? {
                return Ok(());
            }
        }
        let xs = x.to_string();
        let ys = y.to_string();
        let dur = duration_ms.to_string();
        self.adb_runner
            .execute(
                &[
                    "-s", serial, "shell", "input", "swipe", &xs, &ys, &xs, &ys, &dur,
                ],
                duration_ms as f64 / 1000.0 + 4.0,
            )
            .await?;
        Ok(())
    }

    /// Open `url` with an `android.intent.action.VIEW` intent and return the
    /// raw `am start` output.
    ///
    /// adb re-parses the shell arguments with `sh`, so the URL is passed as a
    /// single-quoted argument. That is only safe because the caller must have
    /// run `validate_open_url`, which rejects `'` and every other shell
    /// metacharacter.
    pub async fn start_view_intent(
        &self,
        serial: &str,
        url: &str,
    ) -> Result<String, DroidPathAdbError> {
        let quoted = format!("'{url}'");
        self.adb_runner
            .execute(
                &[
                    "-s",
                    serial,
                    "shell",
                    "am",
                    "start",
                    "-a",
                    "android.intent.action.VIEW",
                    "-d",
                    &quoted,
                ],
                8.0,
            )
            .await
    }

    /// Open an allowlisted Android Settings panel directly via `am start -a <ACTION>`
    /// without traversing the launcher or Settings UI hierarchy.
    pub async fn open_settings_panel(
        &self,
        serial: &str,
        panel: SettingsPanel,
        package: Option<&str>,
    ) -> Result<String, DroidPathAdbError> {
        let action = panel.intent_action();
        if panel == SettingsPanel::AppDetails {
            let pkg = package.map(str::trim).unwrap_or("");
            if !DroidPathAdbRunner::validate_package_name(pkg) {
                return Err(DroidPathAdbError::CommandFailed {
                    exit_code: 2,
                    stderr: format!(
                        "settings:app_details requires a valid Android package name, got '{pkg}'"
                    ),
                });
            }
            let data = format!("package:{pkg}");
            self.adb_runner
                .execute(
                    &[
                        "-s", serial, "shell", "am", "start", "-a", action, "-d", &data,
                    ],
                    8.0,
                )
                .await
        } else {
            self.adb_runner
                .execute(&["-s", serial, "shell", "am", "start", "-a", action], 8.0)
                .await
        }
    }

    /// Run `adb -s <serial> shell <args...>` with a short timeout and return
    /// its stdout. Used for read-only queries such as `wm size`.
    pub async fn shell_query(
        &self,
        serial: &str,
        args: &[&str],
    ) -> Result<String, DroidPathAdbError> {
        let mut full = vec!["-s", serial, "shell"];
        full.extend_from_slice(args);
        self.adb_runner.execute(&full, 8.0).await
    }

    #[allow(clippy::too_many_arguments)]
    pub async fn dispatch_swipe(
        &self,
        serial: &str,
        x1: i32,
        y1: i32,
        x2: i32,
        y2: i32,
        duration_ms: Option<i32>,
        hold_ms: i32,
    ) -> Result<(), DroidPathAdbError> {
        if let Some(client) = self.daemon_client_for_serial(serial).await {
            let daemon_dur = duration_ms
                .unwrap_or(Self::DEFAULT_DAEMON_SWIPE_DURATION_MS)
                .clamp(20, 5000);
            if Self::daemon_did(
                client
                    .inject_swipe(x1, y1, x2, y2, daemon_dur, hold_ms.clamp(0, 1000))
                    .await,
            )? {
                return Ok(());
            }
        }
        let dur = duration_ms.unwrap_or(280).clamp(120, 5000).to_string();
        let (x1s, y1s, x2s, y2s) = (
            x1.to_string(),
            y1.to_string(),
            x2.to_string(),
            y2.to_string(),
        );
        self.adb_runner
            .execute(
                &[
                    "-s", serial, "shell", "input", "swipe", &x1s, &y1s, &x2s, &y2s, &dur,
                ],
                6.0,
            )
            .await?;
        Ok(())
    }

    pub async fn dispatch_keyevent_code(
        &self,
        serial: &str,
        key_code: &str,
    ) -> Result<(), DroidPathAdbError> {
        if let Ok(kc_num) = key_code.parse::<i32>() {
            if let Some(client) = self.daemon_client_for_serial(serial).await {
                if Self::daemon_did(client.inject_keyevent(kc_num).await)? {
                    return Ok(());
                }
            }
        }
        self.adb_runner
            .execute(&["-s", serial, "shell", "input", "keyevent", key_code], 4.0)
            .await?;
        Ok(())
    }

    /// Types text into the focused field.
    ///
    /// Prefers the on-device daemon (`ACTION_SET_TEXT`, needs no shell and
    /// survives relay mode); falls back to adb on a USB-connected host.
    /// Types into the focused field. The daemon replaces the field's text (an empty
    /// `text` clears it), or adds to its end with `append`; adb can only insert at the cursor, which the result tells.
    pub async fn dispatch_type_text(
        &self,
        serial: &str,
        text: &str,
        press_enter: bool,
        append: bool,
    ) -> Result<TypedText, DroidPathAdbError> {
        if let Some(client) = self.daemon_client_for_serial(serial).await {
            // An older daemon ignores `append` and would replace the text.
            if (!append || client.supports_append_text().await)
                && Self::daemon_did(client.inject_type_text(text, press_enter, append).await)?
            {
                return Ok(if append {
                    TypedText::Appended
                } else {
                    TypedText::Replaced
                });
            }
        }
        if text.is_empty() {
            return Err(DroidPathAdbError::ClearTextUnavailable); // adb can only insert
        }
        self.adb_type_text(serial, text).await?;
        if press_enter {
            self.dispatch_keyevent_code(serial, "66").await?;
        }
        Ok(TypedText::AtCursor)
    }

    /// Appends `text` at the cursor through adb, without the daemon.
    async fn adb_type_text(&self, serial: &str, text: &str) -> Result<(), DroidPathAdbError> {
        let (use_clipboard, quoted) = DroidPathAdbRunner::build_safe_type_text_command(text);
        if !use_clipboard {
            self.adb_runner
                .execute(&["-s", serial, "shell", "input", "text", &quoted], 5.0)
                .await?;
        } else {
            self.adb_runner
                .execute(
                    &[
                        "-s",
                        serial,
                        "shell",
                        "cmd",
                        "clipboard",
                        "set",
                        "text",
                        &quoted,
                    ],
                    4.0,
                )
                .await?;
            self.dispatch_keyevent_code(serial, "279").await?;
        }
        Ok(())
    }

    /// `natural_timing` swipe. Returns `true` when the device drew the curve;
    /// adb and daemons without `curved_swipe` draw a straight line.
    pub async fn dispatch_natural_swipe(
        &self,
        serial: &str,
        from: (i32, i32),
        to: (i32, i32),
        swipe: NaturalSwipe,
        hold_ms: i32,
    ) -> Result<bool, DroidPathAdbError> {
        if let Some(client) = self.daemon_client_for_serial(serial).await {
            if client.supports_curved_swipe().await
                && Self::daemon_did(
                    client
                        .inject_swipe_curved(
                            from.0,
                            from.1,
                            to.0,
                            to.1,
                            swipe.duration_ms,
                            hold_ms.clamp(0, 1000),
                            swipe.curve_px,
                        )
                        .await,
                )?
            {
                return Ok(true);
            }
        }
        self.dispatch_swipe(
            serial,
            from.0,
            from.1,
            to.0,
            to.1,
            Some(swipe.duration_ms),
            hold_ms,
        )
        .await?;
        Ok(false)
    }

    /// `natural_timing` typing: inserts `plan` piece by piece with pauses.
    ///
    /// The daemon's `ACTION_SET_TEXT` replaces the whole field, so it gets a
    /// growing prefix. adb appends, so it gets one piece at a time. The two must
    /// not be mixed within one text: the path is chosen by the first piece.
    pub async fn dispatch_natural_type_text(
        &self,
        serial: &str,
        plan: &[(String, u64)],
        press_enter: bool,
        append: bool,
    ) -> Result<TypedText, DroidPathAdbError> {
        let client = self.daemon_client_for_serial(serial).await;
        let mut use_daemon = match client {
            Some(client) => !append || client.supports_append_text().await,
            None => false,
        };
        let mut prefix = String::new();
        for (i, (piece, delay_ms)) in plan.iter().enumerate() {
            prefix.push_str(piece);
            if let Some(client) = client.filter(|_| use_daemon) {
                let typed = if append { piece } else { &prefix };
                if let Err(e) = client.inject_type_text(typed, false, append).await {
                    if i > 0 {
                        return Err(DroidPathAdbError::CommandFailed {
                            exit_code: 1,
                            stderr: format!("typing stopped after {i} insertions: {e}"),
                        });
                    }
                    if e == DaemonClientError::InputTimeout {
                        return Err(DroidPathAdbError::Unconfirmed);
                    }
                    use_daemon = false;
                }
            }
            if !use_daemon {
                self.adb_type_text(serial, piece).await?;
            }
            tokio::time::sleep(std::time::Duration::from_millis(*delay_ms)).await;
        }
        if press_enter {
            self.dispatch_keyevent_code(serial, "66").await?;
        }
        Ok(match (use_daemon, append) {
            (false, _) => TypedText::AtCursor,
            (true, true) => TypedText::Appended,
            (true, false) => TypedText::Replaced,
        })
    }
}

#[async_trait]
impl MacroActionExecutor for DroidPathActionExecutor {
    async fn request_fresh_tree(&self, serial: &str) -> bool {
        match self.daemon_client_for_serial(serial).await {
            Some(client) => client.request_snapshot().await.is_ok(),
            None => false,
        }
    }

    async fn supports_zero_fling_swipes(&self, serial: &str) -> bool {
        self.daemon_client_for_serial(serial).await.is_some()
    }

    async fn execute(
        &self,
        action: &AttributedUIAction,
        serial: &str,
    ) -> Result<(), PathDeviationError> {
        let sig = action.signature();
        let map_err = |e: DroidPathAdbError| PathDeviationError::ActionDispatchFailed {
            step_index: -1,
            action_signature: sig.clone(),
            underlying_message: e.to_string(),
        };

        match action.kind {
            UIActionKind::Tap => {
                let (Some(x), Some(y)) = (action.x, action.y) else {
                    return Err(PathDeviationError::ActionDispatchFailed {
                        step_index: -1,
                        action_signature: sig,
                        underlying_message: "Missing tap coordinates (x, y).".to_string(),
                    });
                };
                self.dispatch_tap(serial, x, y).await.map_err(map_err)?;
            }

            UIActionKind::Swipe => {
                let (Some(x1), Some(y1), Some(x2), Some(y2)) =
                    (action.x, action.y, action.end_x, action.end_y)
                else {
                    return Err(PathDeviationError::ActionDispatchFailed {
                        step_index: -1,
                        action_signature: sig,
                        underlying_message: "Missing swipe coordinates.".to_string(),
                    });
                };
                let is_banner_dismiss = action
                    .target_description
                    .starts_with("Dismiss occluding notification");
                let hold_ms = if is_banner_dismiss {
                    0
                } else {
                    Self::DEFAULT_ZERO_FLING_HOLD_MS
                };
                let is_recorded_scroll = action.target_description.starts_with("explore_scroll_")
                    || action.target_description.starts_with("Smart scroll ");
                let daemon_ready = self.daemon_client_for_serial(serial).await.is_some();
                let effective_dur = if daemon_ready && is_recorded_scroll {
                    Some(
                        action
                            .duration_ms
                            .unwrap_or(Self::DEFAULT_DAEMON_SWIPE_DURATION_MS)
                            .clamp(50, 155),
                    )
                } else {
                    action.duration_ms
                };
                self.dispatch_swipe(serial, x1, y1, x2, y2, effective_dur, hold_ms)
                    .await
                    .map_err(map_err)?;
            }

            UIActionKind::Keyevent => {
                let Some(key_code) =
                    DroidPathAdbRunner::resolve_key_code(&action.target_description)
                else {
                    return Err(PathDeviationError::ActionDispatchFailed {
                        step_index: -1,
                        action_signature: sig,
                        underlying_message: format!(
                            "Unsupported or unsafe keyevent '{}'.",
                            action.target_description
                        ),
                    });
                };
                self.dispatch_keyevent_code(serial, &key_code)
                    .await
                    .map_err(map_err)?;
            }

            UIActionKind::TypeText => {
                // An empty text clears the field; a saved action has no text at all.
                let Some(text) = action.text_input.as_deref() else {
                    return Err(PathDeviationError::ActionDispatchFailed {
                        step_index: -1,
                        action_signature: sig,
                        underlying_message: "Missing textInput payload.".to_string(),
                    });
                };
                self.dispatch_type_text(serial, text, action.press_enter == Some(true), false)
                    .await
                    .map_err(map_err)?;
            }

            UIActionKind::LaunchApp => {
                let pkg = action.target_description.trim();
                if !DroidPathAdbRunner::validate_package_name(pkg) {
                    return Err(PathDeviationError::ActionDispatchFailed {
                        step_index: -1,
                        action_signature: sig,
                        underlying_message: format!("Invalid package name '{pkg}'."),
                    });
                }
                self.adb_runner
                    .execute(
                        &[
                            "-s",
                            serial,
                            "shell",
                            "monkey",
                            "-p",
                            pkg,
                            "-c",
                            "android.intent.category.LAUNCHER",
                            "1",
                        ],
                        6.0,
                    )
                    .await
                    .map_err(map_err)?;
            }
        }
        Ok(())
    }
}

/// Allowlisted Android Settings panels reachable in 1 intent hop without
/// walking the Settings UI hierarchy.
#[derive(Debug, Clone, Copy, PartialEq, Eq, Hash, Serialize, Deserialize)]
#[serde(rename_all = "snake_case")]
pub enum SettingsPanel {
    Wifi,
    Bluetooth,
    Display,
    Sound,
    Battery,
    Apps,
    AppDetails,
    Location,
    Accessibility,
    Security,
    Date,
    Network,
}

impl SettingsPanel {
    pub const ALL_NAMES: &'static [&'static str] = &[
        "wifi",
        "bluetooth",
        "display",
        "sound",
        "battery",
        "apps",
        "app_details",
        "location",
        "accessibility",
        "security",
        "date",
        "network",
    ];

    pub fn parse(raw: &str) -> Option<Self> {
        match raw.trim().to_ascii_lowercase().as_str() {
            "wifi" | "wi-fi" | "wi_fi" => Some(Self::Wifi),
            "bluetooth" | "bt" => Some(Self::Bluetooth),
            "display" | "screen" => Some(Self::Display),
            "sound" | "audio" | "volume" => Some(Self::Sound),
            "battery" | "power" => Some(Self::Battery),
            "apps" | "applications" => Some(Self::Apps),
            "app_details" | "app-details" | "appdetails" => Some(Self::AppDetails),
            "location" | "gps" => Some(Self::Location),
            "accessibility" | "a11y" => Some(Self::Accessibility),
            "security" | "privacy" => Some(Self::Security),
            "date" | "date_time" | "datetime" | "time" => Some(Self::Date),
            "network" | "wireless" | "internet" => Some(Self::Network),
            _ => None,
        }
    }

    pub fn canonical_name(self) -> &'static str {
        match self {
            Self::Wifi => "wifi",
            Self::Bluetooth => "bluetooth",
            Self::Display => "display",
            Self::Sound => "sound",
            Self::Battery => "battery",
            Self::Apps => "apps",
            Self::AppDetails => "app_details",
            Self::Location => "location",
            Self::Accessibility => "accessibility",
            Self::Security => "security",
            Self::Date => "date",
            Self::Network => "network",
        }
    }

    pub fn intent_action(self) -> &'static str {
        match self {
            Self::Wifi => "android.settings.WIFI_SETTINGS",
            Self::Bluetooth => "android.settings.BLUETOOTH_SETTINGS",
            Self::Display => "android.settings.DISPLAY_SETTINGS",
            Self::Sound => "android.settings.SOUND_SETTINGS",
            Self::Battery => "android.intent.action.POWER_USAGE_SUMMARY",
            Self::Apps => "android.settings.APPLICATION_SETTINGS",
            Self::AppDetails => "android.settings.APPLICATION_DETAILS_SETTINGS",
            Self::Location => "android.settings.LOCATION_SOURCE_SETTINGS",
            Self::Accessibility => "android.settings.ACCESSIBILITY_SETTINGS",
            Self::Security => "android.settings.SECURITY_SETTINGS",
            Self::Date => "android.settings.DATE_SETTINGS",
            Self::Network => "android.settings.WIRELESS_SETTINGS",
        }
    }
}

/// Parsed typed shortcut from a `settings:<panel>` URI.
#[derive(Debug, Clone, PartialEq, Eq)]
pub struct SettingsShortcut {
    pub panel: SettingsPanel,
    pub package: Option<String>,
}

/// Parses a `settings:<panel>` shortcut URI (e.g. `settings:wifi`,
/// `settings:app_details/com.example.app`, or
/// `settings:app_details?package=com.example.app`).
///
/// Returns `None` if `raw` does not use the `settings:` scheme so normal URLs
/// continue through `validate_open_url`.
pub fn parse_settings_shortcut(raw: &str) -> Option<Result<SettingsShortcut, String>> {
    let trimmed = raw.trim();
    let lower_prefix = trimmed.get(..9)?.to_ascii_lowercase();
    if lower_prefix != "settings:" {
        return None;
    }
    let rest = trimmed[9..].trim_start_matches('/');
    if rest.is_empty() {
        return Some(Err(format!(
            "Missing settings panel name. Allowed panels: {}.",
            SettingsPanel::ALL_NAMES.join(", ")
        )));
    }
    if rest.chars().any(|c| {
        c.is_whitespace()
            || c.is_control()
            || matches!(
                c,
                '\'' | '"' | '`' | '$' | ';' | '|' | '<' | '>' | '\\' | '&'
            )
    }) {
        return Some(Err(
            "Settings shortcut contains forbidden characters.".to_string()
        ));
    }

    let (panel_part, package_part) = if let Some((p, q)) = rest.split_once('?') {
        let pkg = q
            .strip_prefix("package=")
            .or_else(|| q.strip_prefix("pkg="))
            .map(str::trim);
        match pkg {
            Some(v) if !v.is_empty() => (p, Some(v)),
            _ => {
                return Some(Err(
                    "Invalid settings query; expected '?package=<android.package>'.".to_string(),
                ));
            }
        }
    } else if let Some((p, tail)) = rest.split_once('/') {
        let pkg = tail.trim();
        (p, (!pkg.is_empty()).then_some(pkg))
    } else {
        (rest, None)
    };

    let Some(panel) = SettingsPanel::parse(panel_part) else {
        return Some(Err(format!(
            "Unknown settings panel '{panel_part}'. Allowed panels: {}.",
            SettingsPanel::ALL_NAMES.join(", ")
        )));
    };

    if panel == SettingsPanel::AppDetails {
        let Some(pkg) = package_part else {
            return Some(Err(
                "settings:app_details requires a package name, e.g. 'settings:app_details/com.example.app'."
                    .to_string(),
            ));
        };
        if !DroidPathAdbRunner::validate_package_name(pkg) {
            return Some(Err(format!(
                "Invalid Android package name '{pkg}' for settings:app_details."
            )));
        }
        return Some(Ok(SettingsShortcut {
            panel,
            package: Some(pkg.to_string()),
        }));
    }

    if package_part.is_some() {
        return Some(Err(format!(
            "Settings panel '{}' does not accept a package parameter.",
            panel.canonical_name()
        )));
    }

    Some(Ok(SettingsShortcut {
        panel,
        package: None,
    }))
}

/// Default loopback port served by `DroidPathAccessibilityService` standalone mode.
pub const COMPANION_STANDALONE_DEFAULT_PORT: u16 = 27289;

/// Returns true when a daemon startup failure looks like a `UiAutomation`
/// single-slot conflict (exit 137) or OEM accessibility registration lock.
pub fn is_uiautomation_exclusivity_error(stderr: &str, exit_code: Option<i32>) -> bool {
    if exit_code == Some(137) {
        return true;
    }
    let lower = stderr.to_lowercase();
    lower.contains("uiautomation already registered")
        || lower.contains("uiautomationservice")
        || lower.contains("already connected")
        || (lower.contains("securityexception") && lower.contains("accessibility"))
        || lower.contains("killed")
}

/// Probes a companion `StandaloneServer` endpoint and confirms it responds with
/// a valid NDJSON `hello` frame advertising `daemon_version: "companion"`.
pub async fn probe_companion_endpoint(addr: std::net::SocketAddr, timeout: Duration) -> bool {
    use tokio::io::AsyncBufReadExt;
    let Ok(Ok(stream)) = tokio::time::timeout(timeout, tokio::net::TcpStream::connect(addr)).await
    else {
        return false;
    };
    let mut lines = tokio::io::BufReader::new(stream).lines();
    let Ok(Ok(Some(first_line))) = tokio::time::timeout(timeout, lines.next_line()).await else {
        return false;
    };
    let Ok(value) = serde_json::from_str::<serde_json::Value>(&first_line) else {
        return false;
    };
    value.get("type").and_then(serde_json::Value::as_str) == Some("hello")
        && value
            .get("daemon_version")
            .and_then(serde_json::Value::as_str)
            == Some("companion")
}

#[cfg(test)]
mod relay_disabled_tests {
    use super::*;
    use tokio::io::{AsyncReadExt, AsyncWriteExt};
    use tokio::net::TcpListener;

    #[test]
    fn detects_uiautomation_exclusivity_conflicts() {
        assert!(is_uiautomation_exclusivity_error("", Some(137)));
        assert!(is_uiautomation_exclusivity_error(
            "java.lang.IllegalStateException: UiAutomation already registered",
            Some(1)
        ));
        assert!(is_uiautomation_exclusivity_error(
            "SecurityException: accessibility denied by OEM policy",
            Some(255)
        ));
        assert!(!is_uiautomation_exclusivity_error(
            "file not found",
            Some(1)
        ));
    }

    #[tokio::test]
    async fn probes_companion_standalone_hello_frame() {
        let listener = TcpListener::bind("127.0.0.1:0").await.unwrap();
        let addr = listener.local_addr().unwrap();
        let server = tokio::spawn(async move {
            let (mut sock, _) = listener.accept().await.unwrap();
            let hello = r#"{"type":"hello","protocol_version":1,"format":"ndjson/1","sdk_int":35,"device_model":"Pixel","daemon_version":"companion"}"#;
            sock.write_all(hello.as_bytes()).await.unwrap();
            sock.write_all(b"\n").await.unwrap();
            sock.flush().await.unwrap();
        });
        assert!(probe_companion_endpoint(addr, Duration::from_secs(2)).await);
        server.await.unwrap();
    }

    #[tokio::test]
    async fn disabled_adb_rejects_before_spawning_a_process() {
        let adb = DroidPathAdbRunner::default();
        adb.set_disabled(true);
        let err = adb.execute(&["devices"], 1.0).await.unwrap_err();
        assert!(err.to_string().contains("relay mode"));
    }

    #[tokio::test]
    async fn runner_uses_native_wire_client_without_adb_binary() {
        let listener = TcpListener::bind("127.0.0.1:0").await.unwrap();
        let addr = listener.local_addr().unwrap();

        let server = tokio::spawn(async move {
            let (mut sock, _) = listener.accept().await.unwrap();
            let mut len_buf = [0u8; 4];
            sock.read_exact(&mut len_buf).await.unwrap();
            let len = usize::from_str_radix(std::str::from_utf8(&len_buf).unwrap(), 16).unwrap();
            let mut req = vec![0u8; len];
            sock.read_exact(&mut req).await.unwrap();
            assert_eq!(req, b"host:devices-l");
            let body = b"SER12345               device model:Pixel_9\n";
            sock.write_all(b"OKAY").await.unwrap();
            sock.write_all(format!("{:04x}", body.len()).as_bytes())
                .await
                .unwrap();
            sock.write_all(body).await.unwrap();
        });

        // Point fallback path to a nonexistent binary to prove zero subprocess spawn.
        let runner = DroidPathAdbRunner::with_wire_server(
            addr,
            Some(PathBuf::from("/nonexistent/adb-binary")),
        );
        let devices = runner.list_devices().await.unwrap();
        assert_eq!(devices.len(), 1);
        assert_eq!(devices[0].serial, "SER12345");
        assert_eq!(devices[0].model, "Pixel 9");
        server.await.unwrap();
    }

    #[tokio::test]
    async fn runner_falls_back_to_cli_when_wire_server_unavailable() {
        let listener = TcpListener::bind("127.0.0.1:0").await.unwrap();
        let closed_addr = listener.local_addr().unwrap();
        drop(listener);

        let runner = DroidPathAdbRunner::with_wire_server(
            closed_addr,
            Some(PathBuf::from("/nonexistent/adb-binary")),
        );
        // Should attempt CLI fallback; since /nonexistent/adb-binary isn't executable,
        // it resolves PATH or returns BinaryNotFound rather than panicking.
        let _ = runner.execute(&["version"], 1.0).await;
    }
}
