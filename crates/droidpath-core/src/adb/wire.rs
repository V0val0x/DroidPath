//! Native Rust ADB wire protocol client (`127.0.0.1:5037`).
//!
//! Speaks the ADB host/device TCP protocol directly (4-byte ASCII hex length
//! framing, `host:devices-l`, `host:transport:<serial>`, `shell,v2,raw:`,
//! `exec:`, `host-serial:<serial>:forward:...`, `reverse:...`, and `sync:`
//! push) so hot-path ADB operations avoid spawning an `adb` subprocess.

use std::net::SocketAddr;
use std::path::Path;
use std::time::{Duration, SystemTime, UNIX_EPOCH};

use tokio::io::{AsyncReadExt, AsyncWriteExt};
use tokio::net::TcpStream;

use super::DroidPathAdbError;

const DEFAULT_ADB_HOST: &str = "127.0.0.1";
const DEFAULT_ADB_PORT: u16 = 5037;
const SYNC_MAX_CHUNK_BYTES: usize = 64 * 1024;
const MAX_SHELL_V2_PACKET_BYTES: usize = 16 * 1024 * 1024;

// ADB shell v2 packet IDs (from platform/system/adb/shell_protocol.h)
const SHELL_V2_ID_STDOUT: u8 = 1;
const SHELL_V2_ID_STDERR: u8 = 2;
const SHELL_V2_ID_EXIT: u8 = 3;

#[derive(Debug)]
pub enum AdbWireError {
    /// ADB daemon is not reachable on TCP (e.g. server not started yet) or
    /// `ADB_SERVER_SOCKET` points to a non-TCP transport. Callers should fall
    /// back to the `adb` CLI subprocess.
    Unavailable(String),
    /// Command is not implemented by the native wire client; fall back to CLI.
    UnsupportedCommand,
    /// ADB server/device explicitly rejected the command with `FAIL`.
    DeviceFail(String),
    /// Remote shell command exited with a non-zero status code.
    ShellExit { exit_code: i32, stderr: String },
    /// Wire operation exceeded the caller's timeout.
    TimedOut { seconds: f64 },
    /// Unexpected framing or I/O failure mid-exchange.
    Io(std::io::Error),
}

impl AdbWireError {
    pub fn should_fallback_to_cli(&self) -> bool {
        matches!(self, Self::Unavailable(_) | Self::UnsupportedCommand)
    }

    pub fn into_adb_error(self) -> DroidPathAdbError {
        match self {
            Self::DeviceFail(msg) => DroidPathAdbError::CommandFailed {
                exit_code: 1,
                stderr: msg,
            },
            Self::ShellExit { exit_code, stderr } => {
                DroidPathAdbError::CommandFailed { exit_code, stderr }
            }
            Self::TimedOut { seconds } => DroidPathAdbError::TimedOut { seconds },
            Self::Io(e) => DroidPathAdbError::Io(e),
            Self::Unavailable(msg) => {
                DroidPathAdbError::Io(std::io::Error::new(std::io::ErrorKind::NotConnected, msg))
            }
            Self::UnsupportedCommand => DroidPathAdbError::Io(std::io::Error::new(
                std::io::ErrorKind::Unsupported,
                "ADB command is not supported over the native wire client",
            )),
        }
    }
}

/// Target address of the ADB host server.
#[derive(Debug, Clone, PartialEq, Eq)]
pub enum AdbServerTarget {
    Tcp(String, u16),
    SocketAddr(SocketAddr),
}

impl AdbServerTarget {
    /// Parses `ADB_SERVER_SOCKET` (e.g. `tcp:127.0.0.1:5037`, `tcp:5037`, `127.0.0.1:5037`).
    /// Returns `None` for non-TCP specifications (e.g. `local:...`) so callers fall back to CLI.
    pub fn from_env_spec(spec: Option<&str>) -> Option<Self> {
        let Some(raw) = spec.map(str::trim).filter(|s| !s.is_empty()) else {
            return Some(Self::Tcp(DEFAULT_ADB_HOST.to_string(), DEFAULT_ADB_PORT));
        };
        let rest = if let Some(after_tcp) = raw.strip_prefix("tcp:") {
            after_tcp
        } else if raw.contains("://")
            || raw.starts_with("local:")
            || raw.starts_with("localfilesystem:")
            || raw.starts_with("localabstract:")
            || raw.starts_with("vsock:")
        {
            return None;
        } else {
            raw
        };

        if let Ok(port) = rest.parse::<u16>() {
            return Some(Self::Tcp(DEFAULT_ADB_HOST.to_string(), port));
        }
        if let Some((host, port_str)) = rest.rsplit_once(':') {
            let port = port_str.parse::<u16>().ok()?;
            let clean_host = host.trim_start_matches('[').trim_end_matches(']');
            let target_host = if clean_host.is_empty() || clean_host == "localhost" {
                DEFAULT_ADB_HOST
            } else {
                clean_host
            };
            return Some(Self::Tcp(target_host.to_string(), port));
        }
        None
    }

    async fn connect(&self) -> Result<TcpStream, std::io::Error> {
        match self {
            Self::Tcp(host, port) => TcpStream::connect((host.as_str(), *port)).await,
            Self::SocketAddr(addr) => TcpStream::connect(*addr).await,
        }
    }
}

/// Native async client for the ADB server wire protocol.
#[derive(Debug, Clone)]
pub struct AdbWireClient {
    explicit_target: Option<AdbServerTarget>,
}

impl Default for AdbWireClient {
    fn default() -> Self {
        Self::new()
    }
}

impl AdbWireClient {
    pub fn new() -> Self {
        Self {
            explicit_target: None,
        }
    }

    pub fn with_socket_addr(addr: SocketAddr) -> Self {
        Self {
            explicit_target: Some(AdbServerTarget::SocketAddr(addr)),
        }
    }

    pub fn has_explicit_target(&self) -> bool {
        self.explicit_target.is_some()
    }

    fn resolve_target(&self, env_socket: Option<&str>) -> Result<AdbServerTarget, AdbWireError> {
        if let Some(ref target) = self.explicit_target {
            return Ok(target.clone());
        }
        AdbServerTarget::from_env_spec(env_socket).ok_or_else(|| {
            AdbWireError::Unavailable("Non-TCP ADB_SERVER_SOCKET requires CLI fallback".to_string())
        })
    }

    /// Attempts to execute an `adb` CLI argument slice natively over the ADB wire protocol.
    pub async fn execute_args(
        &self,
        arguments: &[&str],
        env_socket: Option<&str>,
        timeout_secs: f64,
    ) -> Result<Vec<u8>, AdbWireError> {
        let target = self.resolve_target(env_socket)?;
        let timeout = Duration::from_secs_f64(timeout_secs.max(0.2));
        match tokio::time::timeout(timeout, self.dispatch_args(&target, arguments)).await {
            Ok(res) => res,
            Err(_) => Err(AdbWireError::TimedOut {
                seconds: timeout_secs,
            }),
        }
    }

    async fn dispatch_args(
        &self,
        target: &AdbServerTarget,
        arguments: &[&str],
    ) -> Result<Vec<u8>, AdbWireError> {
        match arguments {
            ["devices"] => {
                let raw = self.host_query(target, "host:devices").await?;
                let mut out = b"List of devices attached\n".to_vec();
                out.extend_from_slice(&raw);
                Ok(out)
            }
            ["devices", "-l"] => {
                let raw = self.host_query(target, "host:devices-l").await?;
                let mut out = b"List of devices attached\n".to_vec();
                out.extend_from_slice(&raw);
                Ok(out)
            }
            ["version"] => {
                let raw = self.host_query(target, "host:version").await?;
                let hex = String::from_utf8_lossy(&raw);
                let version_num = u32::from_str_radix(hex.trim(), 16)
                    .map_err(|_| AdbWireError::UnsupportedCommand)?;
                Ok(format!("Android Debug Bridge version 1.0.{version_num}\n").into_bytes())
            }
            ["-s", serial, rest @ ..] => self.dispatch_serial_args(target, serial, rest).await,
            _ => Err(AdbWireError::UnsupportedCommand),
        }
    }

    async fn dispatch_serial_args(
        &self,
        target: &AdbServerTarget,
        serial: &str,
        rest: &[&str],
    ) -> Result<Vec<u8>, AdbWireError> {
        match rest {
            ["get-state"] => {
                let service = format!("host-serial:{serial}:get-state");
                self.host_query(target, &service).await
            }
            ["shell", cmd_args @ ..] if !cmd_args.is_empty() => {
                let cmd = cmd_args.join(" ");
                self.shell(target, serial, &cmd).await
            }
            ["exec-out", cmd_args @ ..] if !cmd_args.is_empty() => {
                let cmd = cmd_args.join(" ");
                self.exec_out(target, serial, &cmd).await
            }
            ["forward", "--remove", local] => {
                let service = format!("host-serial:{serial}:killforward:{local}");
                self.host_action(target, &service).await
            }
            ["forward", "--remove-all"] => {
                let service = format!("host-serial:{serial}:killforward-all");
                self.host_action(target, &service).await
            }
            ["forward", "--list"] => {
                let service = format!("host-serial:{serial}:list-forward");
                self.host_query(target, &service).await
            }
            ["forward", local, remote] if !local.starts_with('-') => {
                let service = format!("host-serial:{serial}:forward:{local};{remote}");
                self.host_forward(target, &service, *local == "tcp:0").await
            }
            ["reverse", "--remove", remote] => {
                let service = format!("reverse:killforward:{remote}");
                self.device_two_stage_action(target, serial, &service, false)
                    .await
            }
            ["reverse", "--remove-all"] => {
                self.device_two_stage_action(target, serial, "reverse:killforward-all", false)
                    .await
            }
            ["reverse", "--list"] => {
                let mut stream = self.open_transport(target, serial).await?;
                send_wire_packet(&mut stream, "reverse:list-forward").await?;
                expect_okay(&mut stream).await?;
                read_hex_prefixed(&mut stream).await
            }
            ["reverse", remote, local] if !remote.starts_with('-') => {
                let service = format!("reverse:forward:{remote};{local}");
                self.device_two_stage_action(target, serial, &service, *remote == "tcp:0")
                    .await
            }
            ["push", local_path, remote_path] if !local_path.starts_with('-') => {
                self.sync_push(target, serial, Path::new(local_path), remote_path)
                    .await
            }
            _ => Err(AdbWireError::UnsupportedCommand),
        }
    }

    async fn connect(&self, target: &AdbServerTarget) -> Result<TcpStream, AdbWireError> {
        let stream = target.connect().await.map_err(|e| match e.kind() {
            std::io::ErrorKind::ConnectionRefused
            | std::io::ErrorKind::NotFound
            | std::io::ErrorKind::AddrNotAvailable => {
                AdbWireError::Unavailable(format!("ADB server unavailable: {e}"))
            }
            _ => AdbWireError::Io(e),
        })?;
        let _ = stream.set_nodelay(true);
        Ok(stream)
    }

    async fn host_query(
        &self,
        target: &AdbServerTarget,
        service: &str,
    ) -> Result<Vec<u8>, AdbWireError> {
        let mut stream = self.connect(target).await?;
        send_wire_packet(&mut stream, service).await?;
        expect_okay(&mut stream).await?;
        read_hex_prefixed(&mut stream).await
    }

    async fn host_action(
        &self,
        target: &AdbServerTarget,
        service: &str,
    ) -> Result<Vec<u8>, AdbWireError> {
        let mut stream = self.connect(target).await?;
        send_wire_packet(&mut stream, service).await?;
        expect_okay(&mut stream).await?;
        // ADB host commands like killforward may emit a second OKAY/FAIL or close.
        let _ = read_optional_second_okay(&mut stream).await?;
        Ok(Vec::new())
    }

    async fn host_forward(
        &self,
        target: &AdbServerTarget,
        service: &str,
        expect_assigned_port: bool,
    ) -> Result<Vec<u8>, AdbWireError> {
        let mut stream = self.connect(target).await?;
        send_wire_packet(&mut stream, service).await?;
        expect_okay(&mut stream).await?;
        let got_second = read_optional_second_okay(&mut stream).await?;
        if got_second && expect_assigned_port {
            let port_bytes = read_hex_prefixed(&mut stream).await?;
            return Ok(port_bytes);
        }
        Ok(Vec::new())
    }

    async fn device_two_stage_action(
        &self,
        target: &AdbServerTarget,
        serial: &str,
        service: &str,
        expect_assigned_port: bool,
    ) -> Result<Vec<u8>, AdbWireError> {
        let mut stream = self.open_transport(target, serial).await?;
        send_wire_packet(&mut stream, service).await?;
        expect_okay(&mut stream).await?;
        let got_second = read_optional_second_okay(&mut stream).await?;
        if got_second && expect_assigned_port {
            let port_bytes = read_hex_prefixed(&mut stream).await?;
            return Ok(port_bytes);
        }
        Ok(Vec::new())
    }

    async fn open_transport(
        &self,
        target: &AdbServerTarget,
        serial: &str,
    ) -> Result<TcpStream, AdbWireError> {
        let mut stream = self.connect(target).await?;
        send_wire_packet(&mut stream, &format!("host:transport:{serial}")).await?;
        expect_okay(&mut stream).await?;
        Ok(stream)
    }

    /// Executes a remote shell command via `shell,v2,raw:<cmd>` so stdout, stderr,
    /// and exit code are accurately separated. Falls back to `exec:<cmd>` if an
    /// older device rejects the v2 shell service.
    async fn shell(
        &self,
        target: &AdbServerTarget,
        serial: &str,
        cmd: &str,
    ) -> Result<Vec<u8>, AdbWireError> {
        let mut stream = self.open_transport(target, serial).await?;
        let v2_service = format!("shell,v2,raw:{cmd}");
        if v2_service.len() > 0xffff {
            return Err(AdbWireError::UnsupportedCommand);
        }
        send_wire_packet(&mut stream, &v2_service).await?;
        match expect_okay(&mut stream).await {
            Ok(()) => read_shell_v2_stream(&mut stream).await,
            Err(AdbWireError::DeviceFail(_)) => self.exec_out(target, serial, cmd).await,
            Err(e) => Err(e),
        }
    }

    async fn exec_out(
        &self,
        target: &AdbServerTarget,
        serial: &str,
        cmd: &str,
    ) -> Result<Vec<u8>, AdbWireError> {
        let mut stream = self.open_transport(target, serial).await?;
        let service = format!("exec:{cmd}");
        if service.len() > 0xffff {
            return Err(AdbWireError::UnsupportedCommand);
        }
        send_wire_packet(&mut stream, &service).await?;
        expect_okay(&mut stream).await?;
        let mut out = Vec::new();
        stream
            .read_to_end(&mut out)
            .await
            .map_err(AdbWireError::Io)?;
        Ok(out)
    }

    async fn sync_push(
        &self,
        target: &AdbServerTarget,
        serial: &str,
        local_path: &Path,
        remote_path: &str,
    ) -> Result<Vec<u8>, AdbWireError> {
        let meta = tokio::fs::metadata(local_path)
            .await
            .map_err(AdbWireError::Io)?;
        if !meta.is_file() {
            return Err(AdbWireError::UnsupportedCommand);
        }
        let file_bytes = tokio::fs::read(local_path)
            .await
            .map_err(AdbWireError::Io)?;
        let mode = file_mode(&meta);
        let mtime = meta
            .modified()
            .ok()
            .and_then(|t| t.duration_since(UNIX_EPOCH).ok())
            .map(|d| d.as_secs() as u32)
            .unwrap_or_else(|| {
                SystemTime::now()
                    .duration_since(UNIX_EPOCH)
                    .map(|d| d.as_secs() as u32)
                    .unwrap_or(0)
            });

        let mut stream = self.open_transport(target, serial).await?;
        send_wire_packet(&mut stream, "sync:").await?;
        expect_okay(&mut stream).await?;

        // Check whether remote_path is an existing directory via STAT.
        let effective_remote = if remote_path.ends_with('/') {
            let file_name = local_path
                .file_name()
                .and_then(|n| n.to_str())
                .ok_or(AdbWireError::UnsupportedCommand)?;
            format!("{remote_path}{file_name}")
        } else {
            send_sync_req(&mut stream, b"STAT", remote_path.as_bytes()).await?;
            let mut stat_hdr = [0u8; 8];
            stream
                .read_exact(&mut stat_hdr)
                .await
                .map_err(AdbWireError::Io)?;
            let stat_id = &stat_hdr[0..4];
            let stat_arg = u32::from_le_bytes(stat_hdr[4..8].try_into().unwrap());
            if stat_id == b"STAT" {
                let mut rest = [0u8; 8];
                stream
                    .read_exact(&mut rest)
                    .await
                    .map_err(AdbWireError::Io)?;
                if (stat_arg & 0o170000) == 0o040000 {
                    let file_name = local_path
                        .file_name()
                        .and_then(|n| n.to_str())
                        .ok_or(AdbWireError::UnsupportedCommand)?;
                    format!("{remote_path}/{file_name}")
                } else {
                    remote_path.to_string()
                }
            } else if stat_id == b"FAIL" {
                let err_len = (stat_arg as usize).min(64 * 1024);
                let mut msg = vec![0u8; err_len];
                if !msg.is_empty() {
                    stream
                        .read_exact(&mut msg)
                        .await
                        .map_err(AdbWireError::Io)?;
                }
                remote_path.to_string()
            } else {
                return Err(AdbWireError::Io(std::io::Error::new(
                    std::io::ErrorKind::InvalidData,
                    format!(
                        "Unexpected ADB sync STAT response header: {:?}",
                        String::from_utf8_lossy(stat_id)
                    ),
                )));
            }
        };

        let send_spec = format!("{effective_remote},{mode}");
        send_sync_req(&mut stream, b"SEND", send_spec.as_bytes()).await?;

        for chunk in file_bytes.chunks(SYNC_MAX_CHUNK_BYTES) {
            send_sync_req(&mut stream, b"DATA", chunk).await?;
        }

        let mut done_pkt = [0u8; 8];
        done_pkt[0..4].copy_from_slice(b"DONE");
        done_pkt[4..8].copy_from_slice(&mtime.to_le_bytes());
        stream
            .write_all(&done_pkt)
            .await
            .map_err(AdbWireError::Io)?;

        let mut resp_hdr = [0u8; 8];
        stream
            .read_exact(&mut resp_hdr)
            .await
            .map_err(AdbWireError::Io)?;
        let resp_id = &resp_hdr[0..4];
        let resp_len = u32::from_le_bytes(resp_hdr[4..8].try_into().unwrap()) as usize;

        if resp_id == b"OKAY" {
            let _ = stream.write_all(b"QUIT\0\0\0\0").await;
            return Ok(Vec::new());
        }
        if resp_id == b"FAIL" {
            let mut msg = vec![0u8; resp_len.min(64 * 1024)];
            if !msg.is_empty() {
                stream
                    .read_exact(&mut msg)
                    .await
                    .map_err(AdbWireError::Io)?;
            }
            let _ = stream.write_all(b"QUIT\0\0\0\0").await;
            return Err(AdbWireError::DeviceFail(
                String::from_utf8_lossy(&msg).trim().to_string(),
            ));
        }

        Err(AdbWireError::Io(std::io::Error::new(
            std::io::ErrorKind::InvalidData,
            format!(
                "Unexpected ADB sync response header: {:?}",
                String::from_utf8_lossy(resp_id)
            ),
        )))
    }
}

fn file_mode(meta: &std::fs::Metadata) -> u32 {
    #[cfg(unix)]
    {
        use std::os::unix::fs::PermissionsExt;
        0o100000 | (meta.permissions().mode() & 0o777)
    }
    #[cfg(not(unix))]
    {
        let _ = meta;
        0o100644
    }
}

async fn send_wire_packet(stream: &mut TcpStream, payload: &str) -> Result<(), AdbWireError> {
    let bytes = payload.as_bytes();
    if bytes.len() > 0xffff {
        return Err(AdbWireError::UnsupportedCommand);
    }
    let header = format!("{:04x}", bytes.len());
    stream
        .write_all(header.as_bytes())
        .await
        .map_err(AdbWireError::Io)?;
    stream.write_all(bytes).await.map_err(AdbWireError::Io)?;
    Ok(())
}

async fn send_sync_req(
    stream: &mut TcpStream,
    id: &[u8; 4],
    payload: &[u8],
) -> Result<(), AdbWireError> {
    let mut hdr = [0u8; 8];
    hdr[0..4].copy_from_slice(id);
    hdr[4..8].copy_from_slice(&(payload.len() as u32).to_le_bytes());
    stream.write_all(&hdr).await.map_err(AdbWireError::Io)?;
    if !payload.is_empty() {
        stream.write_all(payload).await.map_err(AdbWireError::Io)?;
    }
    Ok(())
}

async fn expect_okay(stream: &mut TcpStream) -> Result<(), AdbWireError> {
    let mut status = [0u8; 4];
    stream
        .read_exact(&mut status)
        .await
        .map_err(AdbWireError::Io)?;
    match &status {
        b"OKAY" => Ok(()),
        b"FAIL" => {
            let reason = read_hex_prefixed(stream).await.unwrap_or_default();
            Err(AdbWireError::DeviceFail(
                String::from_utf8_lossy(&reason).trim().to_string(),
            ))
        }
        other => Err(AdbWireError::Io(std::io::Error::new(
            std::io::ErrorKind::InvalidData,
            format!(
                "Unexpected ADB status: {:?}",
                String::from_utf8_lossy(other)
            ),
        ))),
    }
}

/// Reads an optional second `OKAY`/`FAIL` status (used by `forward`/`killforward`/`reverse`).
/// Returns `Ok(true)` if a second `OKAY` was read, `Ok(false)` if the server closed cleanly.
async fn read_optional_second_okay(stream: &mut TcpStream) -> Result<bool, AdbWireError> {
    let mut status = [0u8; 4];
    let mut filled = 0;
    while filled < 4 {
        let n = stream
            .read(&mut status[filled..])
            .await
            .map_err(AdbWireError::Io)?;
        if n == 0 {
            if filled == 0 {
                return Ok(false);
            }
            return Err(AdbWireError::Io(std::io::Error::new(
                std::io::ErrorKind::UnexpectedEof,
                "Truncated second ADB status",
            )));
        }
        filled += n;
    }
    match &status {
        b"OKAY" => Ok(true),
        b"FAIL" => {
            let reason = read_hex_prefixed(stream).await.unwrap_or_default();
            Err(AdbWireError::DeviceFail(
                String::from_utf8_lossy(&reason).trim().to_string(),
            ))
        }
        other => Err(AdbWireError::Io(std::io::Error::new(
            std::io::ErrorKind::InvalidData,
            format!(
                "Unexpected second ADB status: {:?}",
                String::from_utf8_lossy(other)
            ),
        ))),
    }
}

async fn read_hex_prefixed(stream: &mut TcpStream) -> Result<Vec<u8>, AdbWireError> {
    let mut len_buf = [0u8; 4];
    stream
        .read_exact(&mut len_buf)
        .await
        .map_err(AdbWireError::Io)?;
    let len_str = std::str::from_utf8(&len_buf).map_err(|_| {
        AdbWireError::Io(std::io::Error::new(
            std::io::ErrorKind::InvalidData,
            "Invalid UTF-8 in ADB hex length header",
        ))
    })?;
    let len = usize::from_str_radix(len_str, 16).map_err(|_| {
        AdbWireError::Io(std::io::Error::new(
            std::io::ErrorKind::InvalidData,
            format!("Invalid ADB hex length header '{len_str}'"),
        ))
    })?;
    let mut payload = vec![0u8; len];
    if len > 0 {
        stream
            .read_exact(&mut payload)
            .await
            .map_err(AdbWireError::Io)?;
    }
    Ok(payload)
}

async fn read_shell_v2_stream(stream: &mut TcpStream) -> Result<Vec<u8>, AdbWireError> {
    let mut stdout = Vec::new();
    let mut stderr = Vec::new();
    let mut exit_code: Option<i32> = None;

    loop {
        let mut hdr = [0u8; 5];
        let mut filled = 0;
        while filled < 5 {
            let n = stream
                .read(&mut hdr[filled..])
                .await
                .map_err(AdbWireError::Io)?;
            if n == 0 {
                if filled == 0 {
                    // Clean EOF
                    return finalize_shell_v2(stdout, stderr, exit_code);
                }
                return Err(AdbWireError::Io(std::io::Error::new(
                    std::io::ErrorKind::UnexpectedEof,
                    "Truncated ADB shell v2 packet header",
                )));
            }
            filled += n;
        }

        let pkt_id = hdr[0];
        let pkt_len = u32::from_le_bytes(hdr[1..5].try_into().unwrap()) as usize;
        if pkt_len > MAX_SHELL_V2_PACKET_BYTES {
            return Err(AdbWireError::Io(std::io::Error::new(
                std::io::ErrorKind::InvalidData,
                format!("ADB shell v2 packet length {pkt_len} exceeds safety limit"),
            )));
        }
        let mut payload = vec![0u8; pkt_len];
        if pkt_len > 0 {
            stream
                .read_exact(&mut payload)
                .await
                .map_err(AdbWireError::Io)?;
        }

        match pkt_id {
            SHELL_V2_ID_STDOUT => stdout.extend_from_slice(&payload),
            SHELL_V2_ID_STDERR => stderr.extend_from_slice(&payload),
            SHELL_V2_ID_EXIT => {
                if let Some(&code) = payload.first() {
                    exit_code = Some(i32::from(code));
                }
            }
            _ => {}
        }
    }
}

fn finalize_shell_v2(
    stdout: Vec<u8>,
    stderr: Vec<u8>,
    exit_code: Option<i32>,
) -> Result<Vec<u8>, AdbWireError> {
    if let Some(code) = exit_code {
        if code != 0 {
            let err_text = if !stderr.is_empty() {
                String::from_utf8_lossy(&stderr).trim().to_string()
            } else {
                String::from_utf8_lossy(&stdout).trim().to_string()
            };
            return Err(AdbWireError::ShellExit {
                exit_code: code,
                stderr: err_text,
            });
        }
    }
    Ok(stdout)
}

#[cfg(test)]
mod tests {
    use super::*;
    use tokio::net::TcpListener;

    async fn read_wire_req(stream: &mut TcpStream) -> String {
        let mut len_buf = [0u8; 4];
        stream.read_exact(&mut len_buf).await.unwrap();
        let len = usize::from_str_radix(std::str::from_utf8(&len_buf).unwrap(), 16).unwrap();
        let mut body = vec![0u8; len];
        stream.read_exact(&mut body).await.unwrap();
        String::from_utf8(body).unwrap()
    }

    async fn write_hex_msg(stream: &mut TcpStream, msg: &[u8]) {
        let hdr = format!("{:04x}", msg.len());
        stream.write_all(hdr.as_bytes()).await.unwrap();
        stream.write_all(msg).await.unwrap();
    }

    async fn write_shell_v2_pkt(stream: &mut TcpStream, id: u8, payload: &[u8]) {
        let mut hdr = [0u8; 5];
        hdr[0] = id;
        hdr[1..5].copy_from_slice(&(payload.len() as u32).to_le_bytes());
        stream.write_all(&hdr).await.unwrap();
        stream.write_all(payload).await.unwrap();
    }

    #[test]
    fn parses_adb_server_socket_specs() {
        assert_eq!(
            AdbServerTarget::from_env_spec(None),
            Some(AdbServerTarget::Tcp("127.0.0.1".into(), 5037))
        );
        assert_eq!(
            AdbServerTarget::from_env_spec(Some("tcp:5038")),
            Some(AdbServerTarget::Tcp("127.0.0.1".into(), 5038))
        );
        assert_eq!(
            AdbServerTarget::from_env_spec(Some("tcp:localhost:5040")),
            Some(AdbServerTarget::Tcp("127.0.0.1".into(), 5040))
        );
        assert_eq!(
            AdbServerTarget::from_env_spec(Some("tcp:10.0.0.5:5037")),
            Some(AdbServerTarget::Tcp("10.0.0.5".into(), 5037))
        );
        assert_eq!(
            AdbServerTarget::from_env_spec(Some("local:/tmp/adb.sock")),
            None
        );
    }

    #[tokio::test]
    async fn devices_l_wire_query_parses_response() {
        let listener = TcpListener::bind("127.0.0.1:0").await.unwrap();
        let addr = listener.local_addr().unwrap();

        let server = tokio::spawn(async move {
            let (mut sock, _) = listener.accept().await.unwrap();
            assert_eq!(read_wire_req(&mut sock).await, "host:devices-l");
            sock.write_all(b"OKAY").await.unwrap();
            write_hex_msg(
                &mut sock,
                b"emulator-5554          device product:sdk_gphone model:Pixel_8\n",
            )
            .await;
        });

        let client = AdbWireClient::with_socket_addr(addr);
        let out = client
            .execute_args(&["devices", "-l"], None, 2.0)
            .await
            .unwrap();
        let text = String::from_utf8(out).unwrap();
        assert!(text.starts_with("List of devices attached\n"));
        assert!(text.contains("emulator-5554"));
        assert!(text.contains("model:Pixel_8"));
        server.await.unwrap();
    }

    #[tokio::test]
    async fn shell_v2_returns_stdout_and_propagates_nonzero_exit() {
        let listener = TcpListener::bind("127.0.0.1:0").await.unwrap();
        let addr = listener.local_addr().unwrap();

        let server = tokio::spawn(async move {
            // Connection 1: exit 0
            let (mut sock, _) = listener.accept().await.unwrap();
            assert_eq!(read_wire_req(&mut sock).await, "host:transport:SER1");
            sock.write_all(b"OKAY").await.unwrap();
            assert_eq!(
                read_wire_req(&mut sock).await,
                "shell,v2,raw:getprop sys.boot_completed"
            );
            sock.write_all(b"OKAY").await.unwrap();
            write_shell_v2_pkt(&mut sock, SHELL_V2_ID_STDOUT, b"1\n").await;
            write_shell_v2_pkt(&mut sock, SHELL_V2_ID_EXIT, &[0]).await;
            drop(sock);

            // Connection 2: exit 42 with stderr
            let (mut sock, _) = listener.accept().await.unwrap();
            assert_eq!(read_wire_req(&mut sock).await, "host:transport:SER1");
            sock.write_all(b"OKAY").await.unwrap();
            assert_eq!(read_wire_req(&mut sock).await, "shell,v2,raw:false");
            sock.write_all(b"OKAY").await.unwrap();
            write_shell_v2_pkt(&mut sock, SHELL_V2_ID_STDERR, b"boom\n").await;
            write_shell_v2_pkt(&mut sock, SHELL_V2_ID_EXIT, &[42]).await;
        });

        let client = AdbWireClient::with_socket_addr(addr);
        let ok = client
            .execute_args(
                &["-s", "SER1", "shell", "getprop", "sys.boot_completed"],
                None,
                2.0,
            )
            .await
            .unwrap();
        assert_eq!(ok, b"1\n");

        let err = client
            .execute_args(&["-s", "SER1", "shell", "false"], None, 2.0)
            .await
            .unwrap_err();
        match err {
            AdbWireError::ShellExit { exit_code, stderr } => {
                assert_eq!(exit_code, 42);
                assert_eq!(stderr, "boom");
            }
            other => panic!("expected ShellExit, got {other:?}"),
        }
        server.await.unwrap();
    }

    #[tokio::test]
    async fn shell_falls_back_to_exec_when_v2_rejected() {
        let listener = TcpListener::bind("127.0.0.1:0").await.unwrap();
        let addr = listener.local_addr().unwrap();

        let server = tokio::spawn(async move {
            let (mut sock, _) = listener.accept().await.unwrap();
            assert_eq!(read_wire_req(&mut sock).await, "host:transport:OLD1");
            sock.write_all(b"OKAY").await.unwrap();
            assert_eq!(read_wire_req(&mut sock).await, "shell,v2,raw:wm size");
            sock.write_all(b"FAIL").await.unwrap();
            write_hex_msg(&mut sock, b"unsupported").await;
            drop(sock);

            let (mut sock, _) = listener.accept().await.unwrap();
            assert_eq!(read_wire_req(&mut sock).await, "host:transport:OLD1");
            sock.write_all(b"OKAY").await.unwrap();
            assert_eq!(read_wire_req(&mut sock).await, "exec:wm size");
            sock.write_all(b"OKAY").await.unwrap();
            sock.write_all(b"Physical size: 1080x2400\n").await.unwrap();
        });

        let client = AdbWireClient::with_socket_addr(addr);
        let out = client
            .execute_args(&["-s", "OLD1", "shell", "wm", "size"], None, 2.0)
            .await
            .unwrap();
        assert_eq!(out, b"Physical size: 1080x2400\n");
        server.await.unwrap();
    }

    #[tokio::test]
    async fn forward_and_killforward_work_over_wire() {
        let listener = TcpListener::bind("127.0.0.1:0").await.unwrap();
        let addr = listener.local_addr().unwrap();

        let server = tokio::spawn(async move {
            let (mut sock, _) = listener.accept().await.unwrap();
            assert_eq!(
                read_wire_req(&mut sock).await,
                "host-serial:SER1:forward:tcp:27189;localabstract:shadowgraph"
            );
            sock.write_all(b"OKAYOKAY").await.unwrap();
            drop(sock);

            let (mut sock, _) = listener.accept().await.unwrap();
            assert_eq!(
                read_wire_req(&mut sock).await,
                "host-serial:SER1:killforward:tcp:27189"
            );
            sock.write_all(b"OKAYOKAY").await.unwrap();
        });

        let client = AdbWireClient::with_socket_addr(addr);
        client
            .execute_args(
                &[
                    "-s",
                    "SER1",
                    "forward",
                    "tcp:27189",
                    "localabstract:shadowgraph",
                ],
                None,
                2.0,
            )
            .await
            .unwrap();
        client
            .execute_args(
                &["-s", "SER1", "forward", "--remove", "tcp:27189"],
                None,
                2.0,
            )
            .await
            .unwrap();
        server.await.unwrap();
    }

    #[tokio::test]
    async fn sync_push_streams_chunks_and_commits_done() {
        let listener = TcpListener::bind("127.0.0.1:0").await.unwrap();
        let addr = listener.local_addr().unwrap();

        let tmp_dir =
            std::env::temp_dir().join(format!("droidpath-wire-push-{}", std::process::id()));
        let _ = std::fs::create_dir_all(&tmp_dir);
        let local_file = tmp_dir.join("payload.bin");
        let expected_payload = vec![0xABu8; SYNC_MAX_CHUNK_BYTES + 123];
        std::fs::write(&local_file, &expected_payload).unwrap();

        let expected_clone = expected_payload.clone();
        let server = tokio::spawn(async move {
            let (mut sock, _) = listener.accept().await.unwrap();
            assert_eq!(read_wire_req(&mut sock).await, "host:transport:SER1");
            sock.write_all(b"OKAY").await.unwrap();
            assert_eq!(read_wire_req(&mut sock).await, "sync:");
            sock.write_all(b"OKAY").await.unwrap();

            // STAT request
            let mut hdr = [0u8; 8];
            sock.read_exact(&mut hdr).await.unwrap();
            assert_eq!(&hdr[0..4], b"STAT");
            let stat_len = u32::from_le_bytes(hdr[4..8].try_into().unwrap()) as usize;
            let mut stat_path = vec![0u8; stat_len];
            sock.read_exact(&mut stat_path).await.unwrap();
            assert_eq!(stat_path, b"/data/local/tmp/payload.bin");
            // Reply non-existent file (mode 0)
            let mut stat_resp = [0u8; 16];
            stat_resp[0..4].copy_from_slice(b"STAT");
            sock.write_all(&stat_resp).await.unwrap();

            // SEND request
            sock.read_exact(&mut hdr).await.unwrap();
            assert_eq!(&hdr[0..4], b"SEND");
            let send_len = u32::from_le_bytes(hdr[4..8].try_into().unwrap()) as usize;
            let mut send_spec = vec![0u8; send_len];
            sock.read_exact(&mut send_spec).await.unwrap();
            assert!(String::from_utf8(send_spec)
                .unwrap()
                .starts_with("/data/local/tmp/payload.bin,"));

            // DATA chunks until DONE
            let mut received = Vec::new();
            let mut chunk_count = 0;
            loop {
                sock.read_exact(&mut hdr).await.unwrap();
                match &hdr[0..4] {
                    b"DATA" => {
                        let n = u32::from_le_bytes(hdr[4..8].try_into().unwrap()) as usize;
                        assert!(n <= SYNC_MAX_CHUNK_BYTES);
                        let mut buf = vec![0u8; n];
                        sock.read_exact(&mut buf).await.unwrap();
                        received.extend_from_slice(&buf);
                        chunk_count += 1;
                    }
                    b"DONE" => break,
                    other => panic!("unexpected sync id: {other:?}"),
                }
            }
            assert_eq!(chunk_count, 2);
            assert_eq!(received, expected_clone);

            sock.write_all(b"OKAY\0\0\0\0").await.unwrap();
        });

        let client = AdbWireClient::with_socket_addr(addr);
        client
            .execute_args(
                &[
                    "-s",
                    "SER1",
                    "push",
                    local_file.to_str().unwrap(),
                    "/data/local/tmp/payload.bin",
                ],
                None,
                5.0,
            )
            .await
            .unwrap();
        server.await.unwrap();
        let _ = std::fs::remove_dir_all(&tmp_dir);
    }

    #[tokio::test]
    async fn unavailable_server_signals_cli_fallback() {
        // Bind and immediately drop a port so connecting gets ConnectionRefused.
        let listener = TcpListener::bind("127.0.0.1:0").await.unwrap();
        let closed_addr = listener.local_addr().unwrap();
        drop(listener);

        let client = AdbWireClient::with_socket_addr(closed_addr);
        // Windows loopback TCP retries ~2s before returning ConnectionRefused.
        let err = client
            .execute_args(&["devices", "-l"], None, 5.0)
            .await
            .unwrap_err();
        assert!(
            err.should_fallback_to_cli(),
            "expected fallback, got {err:?}"
        );
    }

    #[tokio::test]
    async fn version_formats_hex_protocol_number_like_adb_cli() {
        let listener = TcpListener::bind("127.0.0.1:0").await.unwrap();
        let addr = listener.local_addr().unwrap();

        let server = tokio::spawn(async move {
            let (mut sock, _) = listener.accept().await.unwrap();
            assert_eq!(read_wire_req(&mut sock).await, "host:version");
            sock.write_all(b"OKAY").await.unwrap();
            write_hex_msg(&mut sock, b"0029").await;
        });

        let client = AdbWireClient::with_socket_addr(addr);
        let out = client.execute_args(&["version"], None, 2.0).await.unwrap();
        assert_eq!(
            String::from_utf8(out).unwrap(),
            "Android Debug Bridge version 1.0.41\n"
        );
        server.await.unwrap();
    }

    #[tokio::test]
    async fn sync_push_handles_short_stat_fail_without_hanging() {
        let listener = TcpListener::bind("127.0.0.1:0").await.unwrap();
        let addr = listener.local_addr().unwrap();

        let tmp_dir =
            std::env::temp_dir().join(format!("droidpath-wire-stat-fail-{}", std::process::id()));
        let _ = std::fs::create_dir_all(&tmp_dir);
        let local_file = tmp_dir.join("small.txt");
        std::fs::write(&local_file, b"hello").unwrap();

        let server = tokio::spawn(async move {
            let (mut sock, _) = listener.accept().await.unwrap();
            assert_eq!(read_wire_req(&mut sock).await, "host:transport:SER1");
            sock.write_all(b"OKAY").await.unwrap();
            assert_eq!(read_wire_req(&mut sock).await, "sync:");
            sock.write_all(b"OKAY").await.unwrap();

            // STAT request -> reply with 13-byte FAIL ("FAIL" + len=5 + "nope!")
            let mut hdr = [0u8; 8];
            sock.read_exact(&mut hdr).await.unwrap();
            assert_eq!(&hdr[0..4], b"STAT");
            let stat_len = u32::from_le_bytes(hdr[4..8].try_into().unwrap()) as usize;
            let mut stat_path = vec![0u8; stat_len];
            sock.read_exact(&mut stat_path).await.unwrap();

            let mut fail_resp = Vec::new();
            fail_resp.extend_from_slice(b"FAIL");
            fail_resp.extend_from_slice(&5u32.to_le_bytes());
            fail_resp.extend_from_slice(b"nope!");
            sock.write_all(&fail_resp).await.unwrap();

            // SEND -> DATA -> DONE -> OKAY
            sock.read_exact(&mut hdr).await.unwrap();
            assert_eq!(&hdr[0..4], b"SEND");
            let send_len = u32::from_le_bytes(hdr[4..8].try_into().unwrap()) as usize;
            let mut send_spec = vec![0u8; send_len];
            sock.read_exact(&mut send_spec).await.unwrap();
            loop {
                sock.read_exact(&mut hdr).await.unwrap();
                match &hdr[0..4] {
                    b"DATA" => {
                        let n = u32::from_le_bytes(hdr[4..8].try_into().unwrap()) as usize;
                        let mut buf = vec![0u8; n];
                        sock.read_exact(&mut buf).await.unwrap();
                    }
                    b"DONE" => break,
                    other => panic!("unexpected sync id: {other:?}"),
                }
            }
            sock.write_all(b"OKAY\0\0\0\0").await.unwrap();
        });

        let client = AdbWireClient::with_socket_addr(addr);
        client
            .execute_args(
                &[
                    "-s",
                    "SER1",
                    "push",
                    local_file.to_str().unwrap(),
                    "/data/local/tmp/small.txt",
                ],
                None,
                2.0,
            )
            .await
            .unwrap();
        server.await.unwrap();
        let _ = std::fs::remove_dir_all(&tmp_dir);
    }

    #[tokio::test]
    async fn shell_v2_rejects_oversized_packet_length() {
        let listener = TcpListener::bind("127.0.0.1:0").await.unwrap();
        let addr = listener.local_addr().unwrap();

        let server = tokio::spawn(async move {
            let (mut sock, _) = listener.accept().await.unwrap();
            assert_eq!(read_wire_req(&mut sock).await, "host:transport:SER1");
            sock.write_all(b"OKAY").await.unwrap();
            assert_eq!(read_wire_req(&mut sock).await, "shell,v2,raw:echo hi");
            sock.write_all(b"OKAY").await.unwrap();
            let mut bogus_hdr = [0u8; 5];
            bogus_hdr[0] = SHELL_V2_ID_STDOUT;
            bogus_hdr[1..5].copy_from_slice(&u32::MAX.to_le_bytes());
            sock.write_all(&bogus_hdr).await.unwrap();
        });

        let client = AdbWireClient::with_socket_addr(addr);
        let err = client
            .execute_args(&["-s", "SER1", "shell", "echo", "hi"], None, 2.0)
            .await
            .unwrap_err();
        match err {
            AdbWireError::Io(e) => assert_eq!(e.kind(), std::io::ErrorKind::InvalidData),
            other => panic!("expected InvalidData Io error, got {other:?}"),
        }
        server.await.unwrap();
    }

    #[tokio::test]
    async fn reverse_ephemeral_port_and_list_work_over_wire() {
        let listener = TcpListener::bind("127.0.0.1:0").await.unwrap();
        let addr = listener.local_addr().unwrap();

        let server = tokio::spawn(async move {
            // 1. reverse tcp:0 tcp:17394 -> returns assigned port
            let (mut s1, _) = listener.accept().await.unwrap();
            assert_eq!(read_wire_req(&mut s1).await, "host:transport:SER1");
            s1.write_all(b"OKAY").await.unwrap();
            assert_eq!(
                read_wire_req(&mut s1).await,
                "reverse:forward:tcp:0;tcp:17394"
            );
            s1.write_all(b"OKAY").await.unwrap();
            s1.write_all(b"OKAY").await.unwrap();
            write_hex_msg(&mut s1, b"41234").await;

            // 2. reverse --list
            let (mut s2, _) = listener.accept().await.unwrap();
            assert_eq!(read_wire_req(&mut s2).await, "host:transport:SER1");
            s2.write_all(b"OKAY").await.unwrap();
            assert_eq!(read_wire_req(&mut s2).await, "reverse:list-forward");
            s2.write_all(b"OKAY").await.unwrap();
            write_hex_msg(&mut s2, b"UsbFfs tcp:41234 tcp:17394\n").await;

            // 3. reverse --remove tcp:41234
            let (mut s3, _) = listener.accept().await.unwrap();
            assert_eq!(read_wire_req(&mut s3).await, "host:transport:SER1");
            s3.write_all(b"OKAY").await.unwrap();
            assert_eq!(
                read_wire_req(&mut s3).await,
                "reverse:killforward:tcp:41234"
            );
            s3.write_all(b"OKAY").await.unwrap();
            s3.write_all(b"OKAY").await.unwrap();
        });

        let client = AdbWireClient::with_socket_addr(addr);
        let port = client
            .execute_args(&["-s", "SER1", "reverse", "tcp:0", "tcp:17394"], None, 2.0)
            .await
            .unwrap();
        assert_eq!(String::from_utf8(port).unwrap(), "41234");

        let list = client
            .execute_args(&["-s", "SER1", "reverse", "--list"], None, 2.0)
            .await
            .unwrap();
        assert!(String::from_utf8(list)
            .unwrap()
            .contains("tcp:41234 tcp:17394"));

        client
            .execute_args(
                &["-s", "SER1", "reverse", "--remove", "tcp:41234"],
                None,
                2.0,
            )
            .await
            .unwrap();

        server.await.unwrap();
    }
}
