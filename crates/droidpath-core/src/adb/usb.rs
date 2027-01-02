//! Pure-Rust direct USB ADB bulk transport using `nusb` (no external `adb` binary
//! or `libusb` C dependency required).
//!
//! Implements the Android Debug Bridge USB framing protocol:
//! - 24-byte little-endian header (`CNXN`, `AUTH`, `OPEN`, `OKAY`, `WRTE`, `CLSE`)
//! - RSA authentication using `~/.android/adbkey` (PKCS#1 and PKCS#8 PEM) with
//!   PKCS#1 v1.5 SHA-1 token signing and `AUTH_RSAPUBLICKEY` fallback
//! - Multiplexed stream `OPEN` / `WRTE` / `OKAY` / `CLSE` execution for `devices`
//!   and `shell` / `exec-out` commands when no local ADB server (`127.0.0.1:5037`)
//!   is running.

use std::collections::VecDeque;
use std::path::{Path, PathBuf};
use std::time::Duration;

use async_trait::async_trait;
use base64::engine::general_purpose::STANDARD as BASE64_STANDARD;
use base64::Engine;
use num_bigint::BigUint;
use thiserror::Error;

use super::DroidPathAdbError;

/// ADB USB interface class/subclass/protocol tuple defined by AOSP.
pub const ADB_USB_CLASS: u8 = 0xFF;
pub const ADB_USB_SUBCLASS: u8 = 0x42;
pub const ADB_USB_PROTOCOL: u8 = 0x01;

/// ADB protocol version (classic checksum-verified framing, universally supported).
pub const ADB_VERSION: u32 = 0x0100_0000;
/// Maximum payload size requested during `CNXN` handshake.
pub const ADB_MAX_PAYLOAD: u32 = 256 * 1024;
/// Fixed size in bytes of an ADB USB message header.
pub const ADB_HEADER_LEN: usize = 24;

/// `AUTH` packet `arg0` subtypes.
pub const AUTH_TOKEN: u32 = 1;
pub const AUTH_SIGNATURE: u32 = 2;
pub const AUTH_RSAPUBLICKEY: u32 = 3;

/// ASN.1 DER DigestInfo prefix for SHA-1 (15 bytes).
const SHA1_DIGEST_INFO_PREFIX: [u8; 15] = [
    0x30, 0x21, 0x30, 0x09, 0x06, 0x05, 0x2b, 0x0e, 0x03, 0x02, 0x1a, 0x05, 0x00, 0x04, 0x14,
];

/// ADB USB 4-byte command opcodes (little-endian ASCII).
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
#[repr(u32)]
pub enum AdbUsbCommand {
    Sync = 0x434E_5953, // "SYNC"
    Cnxn = 0x4E58_4E43, // "CNXN"
    Open = 0x4E45_504F, // "OPEN"
    Okay = 0x5941_4B4F, // "OKAY"
    Clse = 0x4553_4C43, // "CLSE"
    Wrte = 0x4554_5257, // "WRTE"
    Auth = 0x4854_5541, // "AUTH"
}

impl AdbUsbCommand {
    pub fn from_u32(raw: u32) -> Option<Self> {
        match raw {
            0x434E_5953 => Some(Self::Sync),
            0x4E58_4E43 => Some(Self::Cnxn),
            0x4E45_504F => Some(Self::Open),
            0x5941_4B4F => Some(Self::Okay),
            0x4553_4C43 => Some(Self::Clse),
            0x4554_5257 => Some(Self::Wrte),
            0x4854_5541 => Some(Self::Auth),
            _ => None,
        }
    }

    #[inline]
    pub fn as_u32(self) -> u32 {
        self as u32
    }

    #[inline]
    pub fn magic(self) -> u32 {
        self.as_u32() ^ 0xFFFF_FFFF
    }
}

/// Decoded ADB USB protocol packet (24-byte header + payload).
#[derive(Debug, Clone, PartialEq, Eq)]
pub struct AdbUsbPacket {
    pub command: AdbUsbCommand,
    pub arg0: u32,
    pub arg1: u32,
    pub payload: Vec<u8>,
}

impl AdbUsbPacket {
    pub fn new(command: AdbUsbCommand, arg0: u32, arg1: u32, payload: Vec<u8>) -> Self {
        Self {
            command,
            arg0,
            arg1,
            payload,
        }
    }

    pub fn checksum(payload: &[u8]) -> u32 {
        payload
            .iter()
            .fold(0u32, |acc, &b| acc.wrapping_add(u32::from(b)))
    }

    /// Encodes the 24-byte little-endian ADB message header.
    pub fn encode_header(&self) -> [u8; ADB_HEADER_LEN] {
        let mut buf = [0u8; ADB_HEADER_LEN];
        buf[0..4].copy_from_slice(&self.command.as_u32().to_le_bytes());
        buf[4..8].copy_from_slice(&self.arg0.to_le_bytes());
        buf[8..12].copy_from_slice(&self.arg1.to_le_bytes());
        buf[12..16].copy_from_slice(&(self.payload.len() as u32).to_le_bytes());
        buf[16..20].copy_from_slice(&Self::checksum(&self.payload).to_le_bytes());
        buf[20..24].copy_from_slice(&self.command.magic().to_le_bytes());
        buf
    }

    /// Decodes a 24-byte header and validates command + magic bytes.
    /// Returns `(command, arg0, arg1, data_length, data_crc32)`.
    pub fn decode_header(raw: &[u8]) -> Result<(AdbUsbCommand, u32, u32, usize, u32), AdbUsbError> {
        if raw.len() != ADB_HEADER_LEN {
            return Err(AdbUsbError::Protocol(format!(
                "expected {ADB_HEADER_LEN}-byte ADB header, got {}",
                raw.len()
            )));
        }
        let cmd_raw = u32::from_le_bytes([raw[0], raw[1], raw[2], raw[3]]);
        let arg0 = u32::from_le_bytes([raw[4], raw[5], raw[6], raw[7]]);
        let arg1 = u32::from_le_bytes([raw[8], raw[9], raw[10], raw[11]]);
        let data_len = u32::from_le_bytes([raw[12], raw[13], raw[14], raw[15]]) as usize;
        let data_crc = u32::from_le_bytes([raw[16], raw[17], raw[18], raw[19]]);
        let magic = u32::from_le_bytes([raw[20], raw[21], raw[22], raw[23]]);

        let command = AdbUsbCommand::from_u32(cmd_raw)
            .ok_or_else(|| AdbUsbError::Protocol(format!("unknown ADB command 0x{cmd_raw:08x}")))?;
        if magic != command.magic() {
            return Err(AdbUsbError::Protocol(format!(
                "invalid ADB magic 0x{magic:08x} for {:?} (expected 0x{:08x})",
                command,
                command.magic()
            )));
        }
        if data_len > 1024 * 1024 {
            return Err(AdbUsbError::Protocol(format!(
                "ADB payload length {data_len} exceeds 1 MiB safety limit"
            )));
        }
        Ok((command, arg0, arg1, data_len, data_crc))
    }

    pub fn from_parts(
        command: AdbUsbCommand,
        arg0: u32,
        arg1: u32,
        expected_crc: u32,
        payload: Vec<u8>,
        verify_checksum: bool,
    ) -> Result<Self, AdbUsbError> {
        if verify_checksum && expected_crc != 0 {
            let actual = Self::checksum(&payload);
            if actual != expected_crc {
                return Err(AdbUsbError::Protocol(format!(
                    "ADB checksum mismatch: expected 0x{expected_crc:08x}, got 0x{actual:08x}"
                )));
            }
        }
        Ok(Self {
            command,
            arg0,
            arg1,
            payload,
        })
    }
}

#[derive(Debug, Error)]
pub enum AdbUsbError {
    #[error("no Android USB devices found with ADB interface (0xFF/0x42/0x01)")]
    NoDeviceFound,
    #[error("USB ADB device '{0}' not found")]
    DeviceNotFound(String),
    #[error("direct USB ADB does not support this command: {0}")]
    UnsupportedCommand(String),
    #[error("USB ADB authentication failed: {0}")]
    AuthFailed(String),
    #[error("USB ADB protocol error: {0}")]
    Protocol(String),
    #[error("USB ADB transport error: {0}")]
    Transport(String),
    #[error("USB ADB operation timed out after {0:.1}s")]
    TimedOut(f64),
    #[error("direct USB ADB is unavailable on this platform")]
    PlatformUnsupported,
}

impl AdbUsbError {
    /// Returns true when `DroidPathAdbRunner` should fall back to the `adb` CLI.
    pub fn should_fallback_to_cli(&self) -> bool {
        matches!(
            self,
            Self::NoDeviceFound
                | Self::DeviceNotFound(_)
                | Self::UnsupportedCommand(_)
                | Self::PlatformUnsupported
                | Self::Transport(_)
        )
    }

    pub fn into_adb_error(self) -> DroidPathAdbError {
        match self {
            Self::TimedOut(seconds) => DroidPathAdbError::TimedOut { seconds },
            other => DroidPathAdbError::CommandFailed {
                exit_code: 1,
                stderr: other.to_string(),
            },
        }
    }
}

/// RSA private key parsed from `~/.android/adbkey` (PKCS#1 or PKCS#8 PEM).
#[derive(Debug, Clone)]
pub struct AdbRsaKey {
    n: BigUint,
    e: BigUint,
    d: BigUint,
    modulus_bytes: usize,
}

impl AdbRsaKey {
    /// Constructs a key from big-endian modulus `n`, public exponent `e`, and
    /// private exponent `d`.
    pub fn from_components(n: BigUint, e: BigUint, d: BigUint) -> Result<Self, AdbUsbError> {
        let bits = n.bits() as usize;
        if bits < 512 {
            return Err(AdbUsbError::AuthFailed(format!(
                "RSA modulus too small ({bits} bits)"
            )));
        }
        let modulus_bytes = bits.div_ceil(8);
        Ok(Self {
            n,
            e,
            d,
            modulus_bytes,
        })
    }

    /// Loads the default ADB RSA private key from `ADB_VENDOR_KEYS` or `~/.android/adbkey`.
    pub fn load_default() -> Option<Self> {
        for path in Self::candidate_key_paths() {
            if let Ok(pem) = std::fs::read_to_string(&path) {
                if let Ok(key) = Self::from_pem(&pem) {
                    return Some(key);
                }
            }
        }
        None
    }

    pub fn candidate_key_paths() -> Vec<PathBuf> {
        let mut paths = Vec::new();
        if let Ok(vendor_keys) = std::env::var("ADB_VENDOR_KEYS") {
            let sep = if cfg!(windows) { ';' } else { ':' };
            for entry in vendor_keys
                .split(sep)
                .map(str::trim)
                .filter(|s| !s.is_empty())
            {
                let p = PathBuf::from(entry);
                if p.is_dir() {
                    paths.push(p.join("adbkey"));
                } else {
                    paths.push(p);
                }
            }
        }
        if let Some(home) = dirs::home_dir() {
            paths.push(home.join(".android").join("adbkey"));
        }
        paths
    }

    pub fn from_file(path: &Path) -> Result<Self, AdbUsbError> {
        let pem = std::fs::read_to_string(path).map_err(|e| {
            AdbUsbError::AuthFailed(format!("failed to read {}: {e}", path.display()))
        })?;
        Self::from_pem(&pem)
    }

    /// Parses a PKCS#1 (`BEGIN RSA PRIVATE KEY`) or PKCS#8 (`BEGIN PRIVATE KEY`) PEM key.
    pub fn from_pem(pem: &str) -> Result<Self, AdbUsbError> {
        let mut b64 = String::new();
        let mut in_block = false;
        let mut is_pkcs8 = false;
        for line in pem.lines() {
            let trimmed = line.trim();
            if trimmed.starts_with("-----BEGIN ") {
                in_block = true;
                is_pkcs8 = trimmed.contains("BEGIN PRIVATE KEY");
                continue;
            }
            if trimmed.starts_with("-----END ") {
                break;
            }
            if in_block && !trimmed.is_empty() {
                b64.push_str(trimmed);
            }
        }
        if b64.is_empty() {
            return Err(AdbUsbError::AuthFailed(
                "PEM file contains no private key block".to_string(),
            ));
        }
        let der = BASE64_STANDARD
            .decode(b64.as_bytes())
            .map_err(|e| AdbUsbError::AuthFailed(format!("invalid PEM base64: {e}")))?;

        if is_pkcs8 {
            Self::from_pkcs8_der(&der)
        } else {
            Self::from_pkcs1_der(&der)
        }
    }

    fn from_pkcs8_der(der: &[u8]) -> Result<Self, AdbUsbError> {
        let mut reader = DerReader::new(der);
        let seq = reader.read_sequence()?;
        let mut inner = DerReader::new(seq);
        let _version = inner.read_integer()?;
        let _alg_id = inner.read_sequence()?;
        let pkcs1_bytes = inner.read_octet_string()?;
        Self::from_pkcs1_der(pkcs1_bytes)
    }

    fn from_pkcs1_der(der: &[u8]) -> Result<Self, AdbUsbError> {
        let mut reader = DerReader::new(der);
        let seq = reader.read_sequence()?;
        let mut inner = DerReader::new(seq);
        let _version = inner.read_integer()?;
        let n_bytes = inner.read_integer()?;
        let e_bytes = inner.read_integer()?;
        let d_bytes = inner.read_integer()?;
        let n = BigUint::from_bytes_be(n_bytes);
        let e = BigUint::from_bytes_be(e_bytes);
        let d = BigUint::from_bytes_be(d_bytes);
        Self::from_components(n, e, d)
    }

    /// Signs a 20-byte ADB `AUTH_TOKEN` using RSASSA-PKCS1-v1_5 with SHA-1 DigestInfo.
    pub fn sign_adb_token(&self, token: &[u8]) -> Result<Vec<u8>, AdbUsbError> {
        let em = self.pkcs1_v15_pad_token(token)?;
        let m = BigUint::from_bytes_be(&em);
        let sig = m.modpow(&self.d, &self.n);
        let raw = sig.to_bytes_be();
        if raw.len() > self.modulus_bytes {
            return Err(AdbUsbError::AuthFailed(
                "RSA signature exceeded modulus length".to_string(),
            ));
        }
        let mut out = vec![0u8; self.modulus_bytes];
        out[self.modulus_bytes - raw.len()..].copy_from_slice(&raw);
        Ok(out)
    }

    /// Verifies an ADB token signature against this key's public `(n, e)`.
    pub fn verify_adb_signature(&self, token: &[u8], signature: &[u8]) -> bool {
        let Ok(expected_em) = self.pkcs1_v15_pad_token(token) else {
            return false;
        };
        if signature.len() != self.modulus_bytes {
            return false;
        }
        let s = BigUint::from_bytes_be(signature);
        let recovered = s.modpow(&self.e, &self.n).to_bytes_be();
        let mut padded = vec![0u8; self.modulus_bytes];
        if recovered.len() > self.modulus_bytes {
            return false;
        }
        padded[self.modulus_bytes - recovered.len()..].copy_from_slice(&recovered);
        padded == expected_em
    }

    fn pkcs1_v15_pad_token(&self, token: &[u8]) -> Result<Vec<u8>, AdbUsbError> {
        if token.len() != 20 {
            return Err(AdbUsbError::AuthFailed(format!(
                "expected 20-byte ADB AUTH_TOKEN, got {} bytes",
                token.len()
            )));
        }
        let t_len = SHA1_DIGEST_INFO_PREFIX.len() + token.len();
        if self.modulus_bytes < t_len + 11 {
            return Err(AdbUsbError::AuthFailed(
                "RSA modulus too short for PKCS#1 v1.5 padding".to_string(),
            ));
        }
        let ps_len = self.modulus_bytes - t_len - 3;
        let mut em = Vec::with_capacity(self.modulus_bytes);
        em.push(0x00);
        em.push(0x01);
        em.extend(std::iter::repeat_n(0xFFu8, ps_len));
        em.push(0x00);
        em.extend_from_slice(&SHA1_DIGEST_INFO_PREFIX);
        em.extend_from_slice(token);
        Ok(em)
    }

    /// Encodes the public key in Android's `RSAPublicKey` base64 + comment NUL-terminated format
    /// required by `AUTH(AUTH_RSAPUBLICKEY)`.
    pub fn encode_adb_public_key(&self, comment: &str) -> Result<Vec<u8>, AdbUsbError> {
        let num_words = self.modulus_bytes.div_ceil(4);
        let mut n_le = self.n.to_bytes_le();
        n_le.resize(num_words * 4, 0);

        let n0 = u32::from_le_bytes([n_le[0], n_le[1], n_le[2], n_le[3]]);
        let n0inv = mod_inverse_neg_u32(n0).ok_or_else(|| {
            AdbUsbError::AuthFailed("RSA modulus is even; cannot compute n0inv".to_string())
        })?;

        // rr = (2^(modulus_bits))^2 mod n
        let r_bits = num_words * 32;
        let r = BigUint::from(1u32) << r_bits;
        let rr = (&r * &r) % &self.n;
        let mut rr_le = rr.to_bytes_le();
        rr_le.resize(num_words * 4, 0);

        let e_u32 =
            self.e.to_u32_digits().first().copied().ok_or_else(|| {
                AdbUsbError::AuthFailed("invalid RSA public exponent".to_string())
            })?;

        let mut raw = Vec::with_capacity(4 + 4 + num_words * 8 + 4);
        raw.extend_from_slice(&(num_words as u32).to_le_bytes());
        raw.extend_from_slice(&n0inv.to_le_bytes());
        raw.extend_from_slice(&n_le);
        raw.extend_from_slice(&rr_le);
        raw.extend_from_slice(&e_u32.to_le_bytes());

        let mut out = BASE64_STANDARD.encode(&raw).into_bytes();
        out.push(b' ');
        out.extend_from_slice(comment.as_bytes());
        out.push(0);
        Ok(out)
    }
}

/// Computes `(-a^-1) mod 2^32` for an odd `a` using Newton-Raphson iteration.
fn mod_inverse_neg_u32(a: u32) -> Option<u32> {
    if a & 1 == 0 {
        return None;
    }
    let mut inv: u32 = 1;
    for _ in 0..5 {
        inv = inv.wrapping_mul(2u32.wrapping_sub(a.wrapping_mul(inv)));
    }
    Some(inv.wrapping_neg())
}

struct DerReader<'a> {
    data: &'a [u8],
    pos: usize,
}

impl<'a> DerReader<'a> {
    fn new(data: &'a [u8]) -> Self {
        Self { data, pos: 0 }
    }

    fn read_tlv(&mut self, expected_tag: u8) -> Result<&'a [u8], AdbUsbError> {
        if self.pos >= self.data.len() {
            return Err(AdbUsbError::AuthFailed(
                "unexpected EOF in DER key".to_string(),
            ));
        }
        let tag = self.data[self.pos];
        self.pos += 1;
        if tag != expected_tag {
            return Err(AdbUsbError::AuthFailed(format!(
                "DER tag mismatch: expected 0x{expected_tag:02x}, got 0x{tag:02x}"
            )));
        }
        let len = self.read_length()?;
        if self.pos + len > self.data.len() {
            return Err(AdbUsbError::AuthFailed(
                "DER element length exceeds buffer".to_string(),
            ));
        }
        let slice = &self.data[self.pos..self.pos + len];
        self.pos += len;
        Ok(slice)
    }

    fn read_length(&mut self) -> Result<usize, AdbUsbError> {
        if self.pos >= self.data.len() {
            return Err(AdbUsbError::AuthFailed(
                "unexpected EOF reading DER length".to_string(),
            ));
        }
        let first = self.data[self.pos];
        self.pos += 1;
        if first & 0x80 == 0 {
            return Ok(usize::from(first));
        }
        let count = usize::from(first & 0x7F);
        if count == 0 || count > 4 || self.pos + count > self.data.len() {
            return Err(AdbUsbError::AuthFailed(
                "invalid DER long-form length".to_string(),
            ));
        }
        let mut len: usize = 0;
        for _ in 0..count {
            len = (len << 8) | usize::from(self.data[self.pos]);
            self.pos += 1;
        }
        Ok(len)
    }

    fn read_sequence(&mut self) -> Result<&'a [u8], AdbUsbError> {
        self.read_tlv(0x30)
    }

    fn read_octet_string(&mut self) -> Result<&'a [u8], AdbUsbError> {
        self.read_tlv(0x04)
    }

    fn read_integer(&mut self) -> Result<&'a [u8], AdbUsbError> {
        let raw = self.read_tlv(0x02)?;
        // Strip leading sign-extension zero byte if present.
        Ok(raw.strip_prefix(&[0x00]).unwrap_or(raw))
    }
}

/// Abstract bulk packet transport for ADB USB sessions (backed by `nusb` in
/// production and mock queues in deterministic tests).
#[async_trait]
pub trait UsbBulkTransport: Send + Sync {
    async fn send_packet(&mut self, packet: &AdbUsbPacket) -> Result<(), AdbUsbError>;
    async fn recv_packet(&mut self, timeout: Duration) -> Result<AdbUsbPacket, AdbUsbError>;
}

/// Parsed metadata from a device's `CNXN` banner.
#[derive(Debug, Clone, PartialEq, Eq, Default)]
pub struct AdbDeviceBanner {
    pub raw: String,
    pub product: Option<String>,
    pub model: Option<String>,
    pub device: Option<String>,
}

impl AdbDeviceBanner {
    pub fn parse(payload: &[u8]) -> Self {
        let raw = String::from_utf8_lossy(payload)
            .trim_end_matches('\0')
            .to_string();
        let mut banner = Self {
            raw: raw.clone(),
            ..Default::default()
        };
        let props = raw.split("::").nth(1).unwrap_or("");
        for kv in props.split(';') {
            if let Some((k, v)) = kv.split_once('=') {
                match k.trim() {
                    "ro.product.name" => banner.product = Some(v.trim().to_string()),
                    "ro.product.model" => banner.model = Some(v.trim().to_string()),
                    "ro.product.device" => banner.device = Some(v.trim().to_string()),
                    _ => {}
                }
            }
        }
        banner
    }
}

/// Authenticated ADB USB session over any [`UsbBulkTransport`].
pub struct AdbUsbSession<T: UsbBulkTransport> {
    transport: T,
    max_payload: usize,
    next_local_id: u32,
    banner: AdbDeviceBanner,
}

impl<T: UsbBulkTransport> AdbUsbSession<T> {
    /// Performs the `CNXN` + optional RSA `AUTH` handshake.
    pub async fn connect(
        mut transport: T,
        rsa_key: Option<&AdbRsaKey>,
        timeout: Duration,
    ) -> Result<Self, AdbUsbError> {
        let cnxn = AdbUsbPacket::new(
            AdbUsbCommand::Cnxn,
            ADB_VERSION,
            ADB_MAX_PAYLOAD,
            b"host::features=stat_v2,shell_v2,cmd\0".to_vec(),
        );
        transport.send_packet(&cnxn).await?;

        let mut tried_signature = false;
        let mut sent_pubkey = false;

        loop {
            let reply = transport.recv_packet(timeout).await?;
            match reply.command {
                AdbUsbCommand::Cnxn => {
                    let max_payload = (reply.arg1 as usize).clamp(4096, ADB_MAX_PAYLOAD as usize);
                    let banner = AdbDeviceBanner::parse(&reply.payload);
                    return Ok(Self {
                        transport,
                        max_payload,
                        next_local_id: 1,
                        banner,
                    });
                }
                AdbUsbCommand::Auth if reply.arg0 == AUTH_TOKEN => {
                    let Some(key) = rsa_key else {
                        return Err(AdbUsbError::AuthFailed(
                            "device requested ADB AUTH but no ~/.android/adbkey was found"
                                .to_string(),
                        ));
                    };
                    if !tried_signature {
                        tried_signature = true;
                        let sig = key.sign_adb_token(&reply.payload)?;
                        let auth_sig =
                            AdbUsbPacket::new(AdbUsbCommand::Auth, AUTH_SIGNATURE, 0, sig);
                        transport.send_packet(&auth_sig).await?;
                    } else if !sent_pubkey {
                        sent_pubkey = true;
                        let pubkey = key.encode_adb_public_key("droidpath@host")?;
                        let auth_pub =
                            AdbUsbPacket::new(AdbUsbCommand::Auth, AUTH_RSAPUBLICKEY, 0, pubkey);
                        transport.send_packet(&auth_pub).await?;
                    } else {
                        return Err(AdbUsbError::AuthFailed(
                            "device rejected both RSA signature and public key".to_string(),
                        ));
                    }
                }
                AdbUsbCommand::Clse => {
                    // Ignore stale CLSE packets left over from a prior host session.
                    continue;
                }
                other => {
                    return Err(AdbUsbError::Protocol(format!(
                        "unexpected packet {:?} during CNXN/AUTH handshake",
                        other
                    )));
                }
            }
        }
    }

    pub fn banner(&self) -> &AdbDeviceBanner {
        &self.banner
    }

    pub fn max_payload(&self) -> usize {
        self.max_payload
    }

    /// Opens an ADB service stream (e.g. `"shell:getprop sys.boot_completed"`),
    /// optionally writes `write_data` via `WRTE`/`OKAY`, and reads all `WRTE`
    /// payloads until `CLSE`.
    pub async fn run_service(
        &mut self,
        destination: &str,
        write_data: Option<&[u8]>,
        timeout: Duration,
    ) -> Result<Vec<u8>, AdbUsbError> {
        let local_id = self.next_local_id;
        self.next_local_id = self.next_local_id.wrapping_add(1).max(1);

        let mut dest_bytes = destination.as_bytes().to_vec();
        if !dest_bytes.ends_with(&[0]) {
            dest_bytes.push(0);
        }
        self.transport
            .send_packet(&AdbUsbPacket::new(
                AdbUsbCommand::Open,
                local_id,
                0,
                dest_bytes,
            ))
            .await?;

        let remote_id = loop {
            let pkt = self.transport.recv_packet(timeout).await?;
            match pkt.command {
                AdbUsbCommand::Okay if pkt.arg1 == local_id => break pkt.arg0,
                AdbUsbCommand::Clse if pkt.arg1 == local_id => {
                    return Err(AdbUsbError::Protocol(format!(
                        "device rejected OPEN for '{destination}'"
                    )));
                }
                _ => continue,
            }
        };

        let mut output = Vec::new();

        if let Some(data) = write_data {
            for chunk in data.chunks(self.max_payload.max(4096)) {
                self.transport
                    .send_packet(&AdbUsbPacket::new(
                        AdbUsbCommand::Wrte,
                        local_id,
                        remote_id,
                        chunk.to_vec(),
                    ))
                    .await?;
                loop {
                    let ack = self.transport.recv_packet(timeout).await?;
                    match ack.command {
                        AdbUsbCommand::Okay if ack.arg1 == local_id => break,
                        AdbUsbCommand::Wrte if ack.arg1 == local_id => {
                            output.extend_from_slice(&ack.payload);
                            self.transport
                                .send_packet(&AdbUsbPacket::new(
                                    AdbUsbCommand::Okay,
                                    local_id,
                                    remote_id,
                                    Vec::new(),
                                ))
                                .await?;
                        }
                        AdbUsbCommand::Clse if ack.arg1 == local_id => {
                            return Err(AdbUsbError::Protocol(
                                "remote closed stream during WRTE".to_string(),
                            ));
                        }
                        _ => continue,
                    }
                }
            }
        }

        loop {
            let pkt = self.transport.recv_packet(timeout).await?;
            match pkt.command {
                AdbUsbCommand::Wrte if pkt.arg1 == local_id => {
                    output.extend_from_slice(&pkt.payload);
                    self.transport
                        .send_packet(&AdbUsbPacket::new(
                            AdbUsbCommand::Okay,
                            local_id,
                            remote_id,
                            Vec::new(),
                        ))
                        .await?;
                }
                AdbUsbCommand::Clse if pkt.arg1 == local_id => {
                    let _ = self
                        .transport
                        .send_packet(&AdbUsbPacket::new(
                            AdbUsbCommand::Clse,
                            local_id,
                            remote_id,
                            Vec::new(),
                        ))
                        .await;
                    return Ok(output);
                }
                _ => continue,
            }
        }
    }

    pub async fn shell(
        &mut self,
        command: &str,
        timeout: Duration,
    ) -> Result<Vec<u8>, AdbUsbError> {
        self.run_service(&format!("shell:{command}"), None, timeout)
            .await
    }
}

/// Drains up to `exact_len - acc.len()` previously buffered bytes into `acc`.
#[cfg_attr(target_os = "android", allow(dead_code))]
fn drain_read_buffer(read_buf: &mut VecDeque<u8>, acc: &mut Vec<u8>, exact_len: usize) {
    let need = exact_len.saturating_sub(acc.len());
    let take = need.min(read_buf.len());
    acc.extend(read_buf.drain(..take));
}

/// Appends up to `exact_len - acc.len()` bytes from `chunk` into `acc` and
/// preserves any trailing bytes from a coalesced USB bulk IN transfer in `read_buf`.
#[cfg_attr(target_os = "android", allow(dead_code))]
fn ingest_bulk_chunk(
    read_buf: &mut VecDeque<u8>,
    acc: &mut Vec<u8>,
    exact_len: usize,
    chunk: &[u8],
) {
    let take = chunk.len().min(exact_len.saturating_sub(acc.len()));
    acc.extend_from_slice(&chunk[..take]);
    if take < chunk.len() {
        read_buf.extend(&chunk[take..]);
    }
}

/// Summary of an attached USB device exposing an ADB bulk interface.
#[derive(Debug, Clone, PartialEq, Eq)]
pub struct UsbAdbDeviceInfo {
    pub serial: String,
    pub product: Option<String>,
    pub manufacturer: Option<String>,
    pub vendor_id: u16,
    pub product_id: u16,
}

#[cfg(not(target_os = "android"))]
mod nusb_backend {
    use super::*;
    use nusb::transfer::{Bulk, In, Out};
    use nusb::{DeviceInfo, Endpoint, Interface};

    pub struct NusbBulkTransport {
        _interface: Interface,
        ep_in: Endpoint<Bulk, In>,
        ep_out: Endpoint<Bulk, Out>,
        max_packet_out: usize,
        max_packet_in: usize,
        read_buf: VecDeque<u8>,
    }

    fn find_adb_interface_and_endpoints(
        dev: &nusb::Device,
    ) -> Result<(u8, u8, u8, usize, usize), AdbUsbError> {
        for config in dev.configurations() {
            for iface in config.interfaces() {
                for alt in iface.alt_settings() {
                    if alt.class() == ADB_USB_CLASS
                        && alt.subclass() == ADB_USB_SUBCLASS
                        && alt.protocol() == ADB_USB_PROTOCOL
                    {
                        let mut ep_in = None;
                        let mut ep_out = None;
                        let mut max_in = 512usize;
                        let mut max_out = 512usize;
                        for ep in alt.endpoints() {
                            if ep.transfer_type() == nusb::descriptors::TransferType::Bulk {
                                match ep.direction() {
                                    nusb::transfer::Direction::In => {
                                        ep_in = Some(ep.address());
                                        max_in = ep.max_packet_size().max(64);
                                    }
                                    nusb::transfer::Direction::Out => {
                                        ep_out = Some(ep.address());
                                        max_out = ep.max_packet_size().max(64);
                                    }
                                }
                            }
                        }
                        if let (Some(in_addr), Some(out_addr)) = (ep_in, ep_out) {
                            return Ok((
                                alt.interface_number(),
                                in_addr,
                                out_addr,
                                max_in,
                                max_out,
                            ));
                        }
                    }
                }
            }
        }
        Err(AdbUsbError::NoDeviceFound)
    }

    pub async fn enumerate_adb_devices() -> Result<Vec<(DeviceInfo, UsbAdbDeviceInfo)>, AdbUsbError>
    {
        let devices = nusb::list_devices()
            .await
            .map_err(|e| AdbUsbError::Transport(format!("nusb list_devices failed: {e}")))?;
        let mut found = Vec::new();
        for info in devices {
            let has_adb_iface = info.interfaces().any(|i| {
                i.class() == ADB_USB_CLASS
                    && i.subclass() == ADB_USB_SUBCLASS
                    && i.protocol() == ADB_USB_PROTOCOL
            });
            if !has_adb_iface {
                continue;
            }
            let serial = info
                .serial_number()
                .map(str::trim)
                .filter(|s| !s.is_empty())
                .map(str::to_string)
                .unwrap_or_else(|| format!("{:04x}:{:04x}", info.vendor_id(), info.product_id()));
            let summary = UsbAdbDeviceInfo {
                serial,
                product: info.product_string().map(str::to_string),
                manufacturer: info.manufacturer_string().map(str::to_string),
                vendor_id: info.vendor_id(),
                product_id: info.product_id(),
            };
            found.push((info, summary));
        }
        Ok(found)
    }

    impl NusbBulkTransport {
        pub async fn open(info: &DeviceInfo) -> Result<Self, AdbUsbError> {
            let device = info
                .open()
                .await
                .map_err(|e| AdbUsbError::Transport(format!("nusb open failed: {e}")))?;
            let (iface_num, in_addr, out_addr, max_in, max_out) =
                find_adb_interface_and_endpoints(&device)?;
            let interface = device
                .claim_interface(iface_num)
                .await
                .map_err(|e| AdbUsbError::Transport(format!("nusb claim_interface failed: {e}")))?;
            let ep_in = interface.endpoint::<Bulk, In>(in_addr).map_err(|e| {
                AdbUsbError::Transport(format!("nusb bulk IN endpoint failed: {e}"))
            })?;
            let ep_out = interface.endpoint::<Bulk, Out>(out_addr).map_err(|e| {
                AdbUsbError::Transport(format!("nusb bulk OUT endpoint failed: {e}"))
            })?;
            Ok(Self {
                _interface: interface,
                ep_in,
                ep_out,
                max_packet_out: max_out,
                max_packet_in: max_in,
                read_buf: VecDeque::new(),
            })
        }

        async fn bulk_write(&mut self, data: &[u8]) -> Result<(), AdbUsbError> {
            let buf = nusb::transfer::Buffer::from(data.to_vec());
            self.ep_out.submit(buf);
            let completion = self.ep_out.next_complete().await;
            completion
                .status
                .map_err(|e| AdbUsbError::Transport(format!("USB bulk OUT failed: {e}")))?;
            if !data.is_empty() && data.len().is_multiple_of(self.max_packet_out) {
                // Send zero-length packet to terminate exact-multiple USB transfer.
                self.ep_out.submit(nusb::transfer::Buffer::new(0));
                let zlp = self.ep_out.next_complete().await;
                zlp.status
                    .map_err(|e| AdbUsbError::Transport(format!("USB ZLP OUT failed: {e}")))?;
            }
            Ok(())
        }

        async fn bulk_read(
            &mut self,
            exact_len: usize,
            timeout: Duration,
        ) -> Result<Vec<u8>, AdbUsbError> {
            let mut acc = Vec::with_capacity(exact_len);
            drain_read_buffer(&mut self.read_buf, &mut acc, exact_len);
            let deadline = tokio::time::Instant::now() + timeout;
            while acc.len() < exact_len {
                let remaining = exact_len - acc.len();
                let req_len = remaining.div_ceil(self.max_packet_in) * self.max_packet_in;
                let req_len = req_len.max(self.max_packet_in);
                let mut buf = self.ep_in.allocate(req_len);
                buf.set_requested_len(req_len);
                self.ep_in.submit(buf);
                let wait = deadline.saturating_duration_since(tokio::time::Instant::now());
                if wait.is_zero() {
                    self.ep_in.cancel_all();
                    let _ = self.ep_in.next_complete().await;
                    return Err(AdbUsbError::TimedOut(timeout.as_secs_f64()));
                }
                let completion = match tokio::time::timeout(wait, self.ep_in.next_complete()).await
                {
                    Ok(c) => c,
                    Err(_) => {
                        self.ep_in.cancel_all();
                        let _ = self.ep_in.next_complete().await;
                        return Err(AdbUsbError::TimedOut(timeout.as_secs_f64()));
                    }
                };
                completion
                    .status
                    .map_err(|e| AdbUsbError::Transport(format!("USB bulk IN failed: {e}")))?;
                let bytes = &completion.buffer[..];
                if bytes.is_empty() {
                    // Ignore zero-length packets (ZLPs) and continue reading until exact_len or timeout.
                    continue;
                }
                ingest_bulk_chunk(&mut self.read_buf, &mut acc, exact_len, bytes);
            }
            Ok(acc)
        }
    }

    #[async_trait]
    impl UsbBulkTransport for NusbBulkTransport {
        async fn send_packet(&mut self, packet: &AdbUsbPacket) -> Result<(), AdbUsbError> {
            let header = packet.encode_header();
            self.bulk_write(&header).await?;
            if !packet.payload.is_empty() {
                self.bulk_write(&packet.payload).await?;
            }
            Ok(())
        }

        async fn recv_packet(&mut self, timeout: Duration) -> Result<AdbUsbPacket, AdbUsbError> {
            let header = self.bulk_read(ADB_HEADER_LEN, timeout).await?;
            let (command, arg0, arg1, data_len, data_crc) = AdbUsbPacket::decode_header(&header)?;
            let payload = if data_len > 0 {
                self.bulk_read(data_len, timeout).await?
            } else {
                Vec::new()
            };
            AdbUsbPacket::from_parts(command, arg0, arg1, data_crc, payload, true)
        }
    }
}

/// High-level direct USB ADB client used by `DroidPathAdbRunner` when the local
/// ADB TCP server (`127.0.0.1:5037`) is not running.
#[derive(Debug, Clone, Default)]
pub struct AdbUsbClient {
    custom_key_path: Option<PathBuf>,
}

impl AdbUsbClient {
    pub fn new() -> Self {
        Self {
            custom_key_path: None,
        }
    }

    pub fn with_key_path(key_path: PathBuf) -> Self {
        Self {
            custom_key_path: Some(key_path),
        }
    }

    fn load_key(&self) -> Option<AdbRsaKey> {
        if let Some(ref p) = self.custom_key_path {
            AdbRsaKey::from_file(p).ok()
        } else {
            AdbRsaKey::load_default()
        }
    }

    pub async fn list_devices(&self) -> Result<Vec<UsbAdbDeviceInfo>, AdbUsbError> {
        #[cfg(not(target_os = "android"))]
        {
            let found = nusb_backend::enumerate_adb_devices().await?;
            Ok(found.into_iter().map(|(_, summary)| summary).collect())
        }
        #[cfg(target_os = "android")]
        {
            Err(AdbUsbError::PlatformUnsupported)
        }
    }

    /// Executes an `adb`-style argument slice over direct USB when supported
    /// (`devices`, `devices -l`, `[-s <serial>] shell <cmd...>`, `[-s <serial>] exec-out <cmd...>`).
    pub async fn execute_args(
        &self,
        arguments: &[&str],
        timeout_secs: f64,
    ) -> Result<Vec<u8>, AdbUsbError> {
        #[cfg(target_os = "android")]
        {
            let _ = (arguments, timeout_secs);
            Err(AdbUsbError::PlatformUnsupported)
        }
        #[cfg(not(target_os = "android"))]
        {
            let (serial, cmd_args) = parse_serial_and_command(arguments)?;
            let timeout = Duration::from_secs_f64(timeout_secs.max(0.5));

            match cmd_args {
                ["devices"] | ["devices", "-l"] => {
                    let devices = self.list_devices().await?;
                    if devices.is_empty() {
                        return Err(AdbUsbError::NoDeviceFound);
                    }
                    let long_format = cmd_args.len() == 2;
                    let mut out = String::from("List of devices attached\n");
                    for dev in devices {
                        if long_format {
                            let model = dev
                                .product
                                .as_deref()
                                .unwrap_or(&dev.serial)
                                .replace(' ', "_");
                            out.push_str(&format!(
                                "{}\tdevice usb:{:04x}:{:04x} model:{}\n",
                                dev.serial, dev.vendor_id, dev.product_id, model
                            ));
                        } else {
                            out.push_str(&format!("{}\tdevice\n", dev.serial));
                        }
                    }
                    Ok(out.into_bytes())
                }
                ["shell", rest @ ..] if !rest.is_empty() => {
                    let command = rest.join(" ");
                    let mut session = self.open_session(serial, timeout).await?;
                    session.shell(&command, timeout).await
                }
                ["exec-out", rest @ ..] if !rest.is_empty() => {
                    let command = rest.join(" ");
                    let mut session = self.open_session(serial, timeout).await?;
                    session
                        .run_service(&format!("exec:{command}"), None, timeout)
                        .await
                }
                ["get-state"] => {
                    let _session = self.open_session(serial, timeout).await?;
                    Ok(b"device\n".to_vec())
                }
                other => Err(AdbUsbError::UnsupportedCommand(other.join(" "))),
            }
        }
    }

    #[cfg(not(target_os = "android"))]
    async fn open_session(
        &self,
        requested_serial: Option<&str>,
        timeout: Duration,
    ) -> Result<AdbUsbSession<nusb_backend::NusbBulkTransport>, AdbUsbError> {
        let devices = nusb_backend::enumerate_adb_devices().await?;
        let (info, _) = if let Some(target) = requested_serial {
            devices
                .into_iter()
                .find(|(_, summary)| summary.serial == target)
                .ok_or_else(|| AdbUsbError::DeviceNotFound(target.to_string()))?
        } else {
            devices
                .into_iter()
                .next()
                .ok_or(AdbUsbError::NoDeviceFound)?
        };
        let transport = nusb_backend::NusbBulkTransport::open(&info).await?;
        let key = self.load_key();
        AdbUsbSession::connect(transport, key.as_ref(), timeout).await
    }
}

#[cfg(not(target_os = "android"))]
fn parse_serial_and_command<'a>(
    arguments: &'a [&'a str],
) -> Result<(Option<&'a str>, &'a [&'a str]), AdbUsbError> {
    if arguments.len() >= 2 && arguments[0] == "-s" {
        Ok((Some(arguments[1]), &arguments[2..]))
    } else if arguments.first().is_some_and(|a| a.starts_with('-')) {
        Err(AdbUsbError::UnsupportedCommand(arguments.join(" ")))
    } else {
        Ok((None, arguments))
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use std::collections::VecDeque;

    struct MockUsbBulkTransport {
        incoming: VecDeque<AdbUsbPacket>,
        sent: Vec<AdbUsbPacket>,
    }

    impl MockUsbBulkTransport {
        fn new(incoming: Vec<AdbUsbPacket>) -> Self {
            Self {
                incoming: incoming.into(),
                sent: Vec::new(),
            }
        }
    }

    #[async_trait]
    impl UsbBulkTransport for MockUsbBulkTransport {
        async fn send_packet(&mut self, packet: &AdbUsbPacket) -> Result<(), AdbUsbError> {
            self.sent.push(packet.clone());
            Ok(())
        }

        async fn recv_packet(&mut self, _timeout: Duration) -> Result<AdbUsbPacket, AdbUsbError> {
            self.incoming
                .pop_front()
                .ok_or_else(|| AdbUsbError::Transport("mock USB stream exhausted".to_string()))
        }
    }

    /// Generates a deterministic 512-bit RSA keypair for fast unit testing of
    /// PKCS#1 v1.5 signing, verification, and Android `RSAPublicKey` encoding.
    fn test_rsa_key() -> AdbRsaKey {
        // Two proven 256-bit primes: p = 2^256 - 189, q = 2^256 - 357 (512-bit modulus n).
        let p = BigUint::parse_bytes(
            b"ffffffffffffffffffffffffffffffffffffffffffffffffffffffffffffff43",
            16,
        )
        .unwrap();
        let q = BigUint::parse_bytes(
            b"fffffffffffffffffffffffffffffffffffffffffffffffffffffffffffffe9b",
            16,
        )
        .unwrap();
        let n = &p * &q;
        let one = BigUint::from(1u32);
        let phi = (&p - &one) * (&q - &one);
        let e = BigUint::from(65537u32);
        let d = mod_inverse_biguint(&e, &phi).unwrap();
        AdbRsaKey::from_components(n, e, d).unwrap()
    }

    fn mod_inverse_biguint(a: &BigUint, m: &BigUint) -> Option<BigUint> {
        use num_bigint::BigInt;
        let a = BigInt::from(a.clone());
        let m_i = BigInt::from(m.clone());
        let (mut t, mut new_t) = (BigInt::from(0), BigInt::from(1));
        let (mut r, mut new_r) = (m_i.clone(), a);
        while new_r != BigInt::from(0) {
            let q = &r / &new_r;
            let next_t = &t - &q * &new_t;
            t = new_t;
            new_t = next_t;
            let next_r = &r - &q * &new_r;
            r = new_r;
            new_r = next_r;
        }
        if r != BigInt::from(1) {
            return None;
        }
        if t < BigInt::from(0) {
            t += &m_i;
        }
        t.to_biguint()
    }

    fn der_encode_tlv(tag: u8, body: &[u8]) -> Vec<u8> {
        let mut out = vec![tag];
        if body.len() < 128 {
            out.push(body.len() as u8);
        } else if body.len() <= 0xFF {
            out.push(0x81);
            out.push(body.len() as u8);
        } else {
            out.push(0x82);
            out.push((body.len() >> 8) as u8);
            out.push((body.len() & 0xFF) as u8);
        }
        out.extend_from_slice(body);
        out
    }

    fn der_encode_int(val: &BigUint) -> Vec<u8> {
        let mut bytes = val.to_bytes_be();
        if bytes.is_empty() || (bytes[0] & 0x80) != 0 {
            bytes.insert(0, 0x00);
        }
        der_encode_tlv(0x02, &bytes)
    }

    fn build_pkcs1_pem(key: &AdbRsaKey) -> String {
        let mut seq = Vec::new();
        seq.extend_from_slice(&der_encode_int(&BigUint::from(0u32)));
        seq.extend_from_slice(&der_encode_int(&key.n));
        seq.extend_from_slice(&der_encode_int(&key.e));
        seq.extend_from_slice(&der_encode_int(&key.d));
        let der = der_encode_tlv(0x30, &seq);
        format!(
            "-----BEGIN RSA PRIVATE KEY-----\n{}\n-----END RSA PRIVATE KEY-----\n",
            BASE64_STANDARD.encode(&der)
        )
    }

    fn build_pkcs8_pem(key: &AdbRsaKey) -> String {
        let mut pkcs1_seq = Vec::new();
        pkcs1_seq.extend_from_slice(&der_encode_int(&BigUint::from(0u32)));
        pkcs1_seq.extend_from_slice(&der_encode_int(&key.n));
        pkcs1_seq.extend_from_slice(&der_encode_int(&key.e));
        pkcs1_seq.extend_from_slice(&der_encode_int(&key.d));
        let pkcs1_der = der_encode_tlv(0x30, &pkcs1_seq);

        let mut pkcs8_seq = Vec::new();
        pkcs8_seq.extend_from_slice(&der_encode_int(&BigUint::from(0u32)));
        pkcs8_seq.extend_from_slice(&der_encode_tlv(0x30, &[]));
        pkcs8_seq.extend_from_slice(&der_encode_tlv(0x04, &pkcs1_der));
        let der = der_encode_tlv(0x30, &pkcs8_seq);
        format!(
            "-----BEGIN PRIVATE KEY-----\n{}\n-----END PRIVATE KEY-----\n",
            BASE64_STANDARD.encode(&der)
        )
    }

    #[test]
    fn packet_header_round_trips_and_rejects_corrupt_magic_or_checksum() {
        let pkt = AdbUsbPacket::new(AdbUsbCommand::Open, 7, 0, b"shell:id\0".to_vec());
        let hdr = pkt.encode_header();
        let (cmd, arg0, arg1, len, crc) = AdbUsbPacket::decode_header(&hdr).unwrap();
        assert_eq!(cmd, AdbUsbCommand::Open);
        assert_eq!(arg0, 7);
        assert_eq!(arg1, 0);
        assert_eq!(len, 9);
        let decoded =
            AdbUsbPacket::from_parts(cmd, arg0, arg1, crc, pkt.payload.clone(), true).unwrap();
        assert_eq!(decoded, pkt);

        // Corrupt magic byte
        let mut bad_magic = hdr;
        bad_magic[20] ^= 0xFF;
        assert!(AdbUsbPacket::decode_header(&bad_magic).is_err());

        // Corrupt checksum
        assert!(AdbUsbPacket::from_parts(cmd, arg0, arg1, crc ^ 1, pkt.payload, true).is_err());
    }

    #[test]
    fn rsa_pem_pkcs1_and_pkcs8_sign_verify_and_encode_adb_pubkey() {
        let orig = test_rsa_key();
        let k1 = AdbRsaKey::from_pem(&build_pkcs1_pem(&orig)).unwrap();
        let k8 = AdbRsaKey::from_pem(&build_pkcs8_pem(&orig)).unwrap();

        let token = [0x42u8; 20];
        let sig1 = k1.sign_adb_token(&token).unwrap();
        let sig8 = k8.sign_adb_token(&token).unwrap();
        assert_eq!(sig1, sig8);
        assert!(orig.verify_adb_signature(&token, &sig1));

        let mut tampered = sig1.clone();
        tampered[0] ^= 0x01;
        assert!(!orig.verify_adb_signature(&token, &tampered));

        let pubkey = k1.encode_adb_public_key("test@droidpath").unwrap();
        let pub_str = std::str::from_utf8(&pubkey[..pubkey.len() - 1]).unwrap();
        assert!(pubkey.ends_with(&[0]));
        assert!(pub_str.ends_with(" test@droidpath"));
        let b64_part = pub_str.split(' ').next().unwrap();
        let decoded = BASE64_STANDARD.decode(b64_part).unwrap();
        let words = u32::from_le_bytes([decoded[0], decoded[1], decoded[2], decoded[3]]) as usize;
        assert_eq!(decoded.len(), 4 + 4 + words * 8 + 4);
    }

    #[tokio::test]
    async fn usb_session_authenticates_with_rsa_and_runs_shell_stream() {
        let key = test_rsa_key();
        let token = vec![0xABu8; 20];
        let transport = MockUsbBulkTransport::new(vec![
            AdbUsbPacket::new(AdbUsbCommand::Auth, AUTH_TOKEN, 0, token.clone()),
            AdbUsbPacket::new(
                AdbUsbCommand::Cnxn,
                ADB_VERSION,
                65536,
                b"device::ro.product.model=Pixel_9;ro.product.device=tokay\0".to_vec(),
            ),
            AdbUsbPacket::new(AdbUsbCommand::Okay, 99, 1, Vec::new()),
            AdbUsbPacket::new(AdbUsbCommand::Wrte, 99, 1, b"1\n".to_vec()),
            AdbUsbPacket::new(AdbUsbCommand::Clse, 99, 1, Vec::new()),
        ]);

        let mut session = AdbUsbSession::connect(transport, Some(&key), Duration::from_secs(2))
            .await
            .unwrap();
        assert_eq!(session.banner().model.as_deref(), Some("Pixel_9"));
        assert_eq!(session.max_payload(), 65536);

        let out = session
            .shell("getprop sys.boot_completed", Duration::from_secs(2))
            .await
            .unwrap();
        assert_eq!(out, b"1\n");

        // Verify exact host packet sequence: CNXN, AUTH(SIG), OPEN, OKAY, CLSE
        let sent = &session.transport.sent;
        assert_eq!(sent.len(), 5);
        assert_eq!(sent[0].command, AdbUsbCommand::Cnxn);
        assert_eq!(sent[1].command, AdbUsbCommand::Auth);
        assert_eq!(sent[1].arg0, AUTH_SIGNATURE);
        assert!(key.verify_adb_signature(&token, &sent[1].payload));
        assert_eq!(sent[2].command, AdbUsbCommand::Open);
        assert_eq!(sent[2].payload, b"shell:getprop sys.boot_completed\0");
        assert_eq!(sent[3].command, AdbUsbCommand::Okay);
        assert_eq!(sent[4].command, AdbUsbCommand::Clse);
    }

    #[tokio::test]
    async fn usb_session_falls_back_to_rsapublickey_when_signature_unrecognized() {
        let key = test_rsa_key();
        let token = vec![0x55u8; 20];
        let transport = MockUsbBulkTransport::new(vec![
            AdbUsbPacket::new(AdbUsbCommand::Auth, AUTH_TOKEN, 0, token.clone()),
            AdbUsbPacket::new(AdbUsbCommand::Auth, AUTH_TOKEN, 0, token),
            AdbUsbPacket::new(
                AdbUsbCommand::Cnxn,
                ADB_VERSION,
                ADB_MAX_PAYLOAD,
                b"device::ro.product.model=Galaxy_S25\0".to_vec(),
            ),
        ]);

        let session = AdbUsbSession::connect(transport, Some(&key), Duration::from_secs(2))
            .await
            .unwrap();
        assert_eq!(session.banner().model.as_deref(), Some("Galaxy_S25"));
        assert_eq!(session.transport.sent[1].arg0, AUTH_SIGNATURE);
        assert_eq!(session.transport.sent[2].arg0, AUTH_RSAPUBLICKEY);
    }

    #[tokio::test]
    async fn usb_session_preserves_full_duplex_wrte_received_during_write_ack_wait() {
        let transport = MockUsbBulkTransport::new(vec![
            AdbUsbPacket::new(
                AdbUsbCommand::Cnxn,
                ADB_VERSION,
                ADB_MAX_PAYLOAD,
                b"device::ro.product.model=Pixel_9\0".to_vec(),
            ),
            // OPEN -> OKAY
            AdbUsbPacket::new(AdbUsbCommand::Okay, 42, 1, Vec::new()),
            // Device sends WRTE BEFORE sending OKAY for our WRTE (legal full-duplex ADB)
            AdbUsbPacket::new(AdbUsbCommand::Wrte, 42, 1, b"early-".to_vec()),
            AdbUsbPacket::new(AdbUsbCommand::Okay, 42, 1, Vec::new()),
            AdbUsbPacket::new(AdbUsbCommand::Wrte, 42, 1, b"done\n".to_vec()),
            AdbUsbPacket::new(AdbUsbCommand::Clse, 42, 1, Vec::new()),
        ]);

        let mut session = AdbUsbSession::connect(transport, None, Duration::from_secs(2))
            .await
            .unwrap();
        let out = session
            .run_service("shell:cat", Some(b"input"), Duration::from_secs(2))
            .await
            .unwrap();
        assert_eq!(out, b"early-done\n");
    }

    #[test]
    fn rsa_sign_rejects_non_20_byte_auth_token() {
        let key = test_rsa_key();
        let err = key.sign_adb_token(&[0x11u8; 19]).unwrap_err();
        assert!(err.to_string().contains("20-byte"));
        let err2 = key.sign_adb_token(&[0x11u8; 21]).unwrap_err();
        assert!(err2.to_string().contains("20-byte"));
    }

    #[test]
    fn coalesced_bulk_read_buffer_preserves_trailing_bytes_across_reads() {
        let mut read_buf = VecDeque::new();
        // Simulate a single USB transfer carrying a 24-byte header + 5-byte payload.
        let pkt = AdbUsbPacket::new(AdbUsbCommand::Wrte, 1, 2, b"hello".to_vec());
        let mut coalesced = pkt.encode_header().to_vec();
        coalesced.extend_from_slice(&pkt.payload);

        let mut header_acc = Vec::with_capacity(ADB_HEADER_LEN);
        drain_read_buffer(&mut read_buf, &mut header_acc, ADB_HEADER_LEN);
        ingest_bulk_chunk(&mut read_buf, &mut header_acc, ADB_HEADER_LEN, &coalesced);
        assert_eq!(header_acc.len(), ADB_HEADER_LEN);
        assert_eq!(read_buf.len(), 5);

        let mut payload_acc = Vec::with_capacity(5);
        drain_read_buffer(&mut read_buf, &mut payload_acc, 5);
        assert_eq!(payload_acc, b"hello");
        assert!(read_buf.is_empty());
    }
}
