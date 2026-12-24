//! RFC 3339 text for UTC timestamps in saved files, traces and tool output.
//!
//! Files written by earlier releases have fixed fraction widths: none, 3, 6 or 9
//! digits, always with a `Z` suffix. `time`'s own RFC 3339 formatter trims trailing
//! zeros instead (`.12Z`), so the text is written here and only parsing uses the crate.

use std::fmt::Write as _;

use serde::{de, Deserialize, Deserializer, Serializer};
use time::format_description::well_known::Rfc3339;
use time::{OffsetDateTime, UtcOffset};

fn push_date_time(out: &mut String, t: OffsetDateTime, separator: char) {
    let _ = write!(
        out,
        "{:04}-{:02}-{:02}{separator}{:02}:{:02}:{:02}",
        t.year(),
        u8::from(t.month()),
        t.day(),
        t.hour(),
        t.minute(),
        t.second()
    );
}

/// `2026-12-24T15:37:00Z`; the fraction is cut off, not rounded.
pub fn rfc3339_secs(t: &OffsetDateTime) -> String {
    let mut out = String::with_capacity(20);
    push_date_time(&mut out, t.to_offset(UtcOffset::UTC), 'T');
    out.push('Z');
    out
}

/// `2026-12-24T15:37:00.123Z`; always 3 digits, cut off, not rounded.
pub fn rfc3339_millis(t: &OffsetDateTime) -> String {
    let t = t.to_offset(UtcOffset::UTC);
    let mut out = String::with_capacity(24);
    push_date_time(&mut out, t, 'T');
    let _ = write!(out, ".{:03}Z", t.millisecond());
    out
}

/// The shortest of 0, 3, 6 or 9 fraction digits that keeps the full value.
pub fn rfc3339_auto(t: &OffsetDateTime) -> String {
    let t = t.to_offset(UtcOffset::UTC);
    let mut out = String::with_capacity(30);
    push_date_time(&mut out, t, 'T');
    let nanos = t.nanosecond();
    let _ = if nanos == 0 {
        Ok(())
    } else if nanos.is_multiple_of(1_000_000) {
        write!(out, ".{:03}", nanos / 1_000_000)
    } else if nanos.is_multiple_of(1_000) {
        write!(out, ".{:06}", nanos / 1_000)
    } else {
        write!(out, ".{nanos:09}")
    };
    out.push('Z');
    out
}

/// `2026-12-24 15:37:00.123`, for the HTML trace report.
pub fn display_millis(t: &OffsetDateTime) -> String {
    let t = t.to_offset(UtcOffset::UTC);
    let mut out = String::with_capacity(23);
    push_date_time(&mut out, t, ' ');
    let _ = write!(out, ".{:03}", t.millisecond());
    out
}

/// `20261224T153700`, for file names.
pub fn file_stamp(t: &OffsetDateTime) -> String {
    rfc3339_secs(t)
        .chars()
        .filter(|c| !matches!(c, '-' | ':' | 'Z'))
        .collect()
}

/// Parses RFC 3339 text with any offset and converts it to UTC.
pub fn parse_rfc3339(s: &str) -> Result<OffsetDateTime, String> {
    OffsetDateTime::parse(s, &Rfc3339)
        .map_err(|e| e.to_string())?
        .checked_to_offset(UtcOffset::UTC)
        .ok_or_else(|| "timestamp is out of range".to_string())
}

/// Serde `with` module: whole seconds, as in Swift's `.iso8601` strategy.
pub mod serde_secs {
    use super::*;

    pub fn serialize<S: Serializer>(t: &OffsetDateTime, s: S) -> Result<S::Ok, S::Error> {
        s.serialize_str(&rfc3339_secs(t))
    }

    pub fn deserialize<'de, D: Deserializer<'de>>(d: D) -> Result<OffsetDateTime, D::Error> {
        parse_rfc3339(&String::deserialize(d)?).map_err(de::Error::custom)
    }
}

/// Serde `with` module: full precision, see [`rfc3339_auto`].
pub mod serde_auto {
    use super::*;

    pub use super::serde_secs::deserialize;

    pub fn serialize<S: Serializer>(t: &OffsetDateTime, s: S) -> Result<S::Ok, S::Error> {
        s.serialize_str(&rfc3339_auto(t))
    }
}
