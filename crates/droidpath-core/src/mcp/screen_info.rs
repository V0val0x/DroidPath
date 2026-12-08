//! Parsers for the `wm size`, `wm density` and `dumpsys input` output behind
//! `android_get_screen_info`. They are pure functions so they can be tested
//! without a device.

use serde::Serialize;

/// Screen geometry reported by `android_get_screen_info`.
#[derive(Debug, Clone, PartialEq, Eq, Serialize)]
pub struct ScreenInfo {
    pub width: i32,
    pub height: i32,
    pub density_dpi: i32,
    pub rotation: u8,
    pub orientation: &'static str,
}

impl ScreenInfo {
    pub fn new(width: i32, height: i32, density_dpi: i32, rotation: u8) -> Self {
        Self {
            width,
            height,
            density_dpi,
            rotation,
            orientation: orientation_for(rotation),
        }
    }
}

/// 0 and 2 are portrait, 1 and 3 are landscape.
pub fn orientation_for(rotation: u8) -> &'static str {
    match rotation {
        1 | 3 => "landscape",
        _ => "portrait",
    }
}

/// Value of the first line that starts (after trimming) with `label`.
fn labelled_value<'a>(out: &'a str, label: &str) -> Option<&'a str> {
    out.lines()
        .find_map(|line| line.trim().strip_prefix(label))
        .map(str::trim)
}

fn parse_size_value(value: &str) -> Option<(i32, i32)> {
    let (w, h) = value.split_once('x')?;
    let w: i32 = w.trim().parse().ok()?;
    let h: i32 = h.trim().parse().ok()?;
    (w > 0 && h > 0).then_some((w, h))
}

fn parse_density_value(value: &str) -> Option<i32> {
    value.parse::<i32>().ok().filter(|d| *d > 0)
}

/// Parse `adb shell wm size`. `Override size` wins over `Physical size`.
pub fn parse_wm_size(out: &str) -> Option<(i32, i32)> {
    labelled_value(out, "Override size:")
        .and_then(parse_size_value)
        .or_else(|| labelled_value(out, "Physical size:").and_then(parse_size_value))
}

/// Parse `adb shell wm density`. `Override density` wins over `Physical density`.
pub fn parse_wm_density(out: &str) -> Option<i32> {
    labelled_value(out, "Override density:")
        .and_then(parse_density_value)
        .or_else(|| labelled_value(out, "Physical density:").and_then(parse_density_value))
}

/// Parse the `SurfaceOrientation: N` line of `dumpsys input` (N in 0..=3).
pub fn parse_rotation(dumpsys_input: &str) -> Option<u8> {
    labelled_value(dumpsys_input, "SurfaceOrientation:")
        .and_then(|v| v.parse::<u8>().ok())
        .filter(|r| *r <= 3)
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn prefers_override_size() {
        assert_eq!(
            parse_wm_size("Physical size: 1080x2424\nOverride size: 720x1616\n"),
            Some((720, 1616))
        );
        assert_eq!(
            parse_wm_size("Physical size: 1080x2424\n"),
            Some((1080, 2424))
        );
        assert_eq!(parse_wm_size("garbage"), None);
    }

    #[test]
    fn parses_density_and_rotation() {
        assert_eq!(
            parse_wm_density("Physical density: 420\nOverride density: 360"),
            Some(360)
        );
        assert_eq!(parse_rotation("  SurfaceOrientation: 1\n"), Some(1));
    }

    #[test]
    fn wm_size_handles_crlf_whitespace_and_noise() {
        assert_eq!(
            parse_wm_size("Physical size: 1080x2424\r\nOverride size: 720x1616\r\n"),
            Some((720, 1616))
        );
        assert_eq!(
            parse_wm_size("  \t Physical size: 1080x2424  \r\n\r\n"),
            Some((1080, 2424))
        );
        assert_eq!(
            parse_wm_size("WARNING: linker noise\nsome 640x480 text\nPhysical size: 1080x2424\ntrailing line 1x1\n"),
            Some((1080, 2424))
        );
        // An unlabelled size in noise is not a size.
        assert_eq!(parse_wm_size("noise 1080x2424 noise"), None);
    }

    #[test]
    fn wm_size_rejects_malformed_values() {
        for bad in [
            "",
            "Physical size: 1080",
            "Physical size: axb",
            "Physical size: 0x0",
            "Physical size: -1x5",
            "Physical size: 1080x",
        ] {
            assert_eq!(parse_wm_size(bad), None, "{bad:?}");
        }
        // A malformed override falls back to the physical size.
        assert_eq!(
            parse_wm_size("Physical size: 1080x2424\nOverride size: oops\n"),
            Some((1080, 2424))
        );
    }

    #[test]
    fn wm_density_negative_cases() {
        for bad in [
            "",
            "garbage",
            "Physical density: abc",
            "Physical density: 0",
            "Override density: -5",
        ] {
            assert_eq!(parse_wm_density(bad), None, "{bad:?}");
        }
        assert_eq!(parse_wm_density("Physical density: 420\r\n"), Some(420));
        assert_eq!(
            parse_wm_density("Physical density: 420\r\nOverride density: junk\r\n"),
            Some(420)
        );
    }

    #[test]
    fn rotation_negative_cases() {
        for bad in [
            "",
            "garbage",
            "SurfaceOrientation: x",
            "SurfaceOrientation: 4",
            "SurfaceOrientation: 255",
            "SurfaceOrientation: -1",
            "SurfaceOrientation: 256",
        ] {
            assert_eq!(parse_rotation(bad), None, "{bad:?}");
        }
        for (text, want) in [
            ("SurfaceOrientation: 0", 0),
            ("x\r\n  SurfaceOrientation: 2\r\n", 2),
            ("SurfaceOrientation: 3", 3),
        ] {
            assert_eq!(parse_rotation(text), Some(want), "{text:?}");
        }
    }

    #[test]
    fn orientation_maps_all_rotations() {
        assert_eq!(orientation_for(0), "portrait");
        assert_eq!(orientation_for(1), "landscape");
        assert_eq!(orientation_for(2), "portrait");
        assert_eq!(orientation_for(3), "landscape");
        assert_eq!(ScreenInfo::new(1, 2, 3, 3).orientation, "landscape");
    }
}
