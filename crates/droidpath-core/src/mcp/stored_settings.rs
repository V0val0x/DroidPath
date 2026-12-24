//! The allow-list behind `android_get_setting`, and the meaning of its values.
//! Pure parts only, so they can be tested without a device.
//!
//! What reaches adb is always a `&'static str` from [`ALLOWED`]; the text the
//! caller sent is only compared with it.

/// One Android setting that may be read.
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub struct StoredSetting {
    pub key: &'static str,
    pub namespace: &'static str,
}

/// Every setting that can be read. All of them hold a whole number.
pub const ALLOWED: [StoredSetting; 4] = [
    StoredSetting {
        key: "bluetooth_on",
        namespace: "global",
    },
    StoredSetting {
        key: "wifi_on",
        namespace: "global",
    },
    StoredSetting {
        key: "airplane_mode_on",
        namespace: "global",
    },
    StoredSetting {
        key: "screen_brightness",
        namespace: "system",
    },
];

impl StoredSetting {
    /// The entry whose key is exactly `key`.
    pub fn find(key: &str) -> Result<Self, String> {
        ALLOWED
            .into_iter()
            .find(|setting| setting.key == key)
            .ok_or_else(|| {
                let keys: Vec<&str> = ALLOWED.iter().map(|s| s.key).collect();
                format!("'key' must be one of: {}.", keys.join(", "))
            })
    }

    /// The stored value from the output of `settings get`: `None` when it was
    /// never set. Anything but a whole number is refused and not repeated.
    pub fn parse(self, output: &str) -> Result<Option<String>, String> {
        let value = output.trim();
        if value == "null" {
            return Ok(None);
        }
        if value.is_empty() || value.len() > 10 || !value.bytes().all(|b| b.is_ascii_digit()) {
            return Err(format!("could not read the setting '{}'", self.key));
        }
        Ok(Some(value.to_string()))
    }

    /// Whether the value means on or off. `None` for a setting that is no
    /// switch, and for values without a clear meaning, such as Bluetooth's 2
    /// (switched off by airplane mode, to be switched on again after it).
    pub fn is_on(self, value: &str) -> Option<bool> {
        match (self.key, value) {
            ("screen_brightness", _) => None,
            (_, "0") => Some(false),
            (_, "1") => Some(true),
            // Wi-Fi switched on during airplane mode, and off because of it.
            ("wifi_on", "2") => Some(true),
            ("wifi_on", "3") => Some(false),
            _ => None,
        }
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn only_exact_keys_are_found() {
        for setting in ALLOWED {
            assert_eq!(StoredSetting::find(setting.key), Ok(setting));
        }
        for bad in [
            "",
            "android_id",
            "Bluetooth_on",
            " bluetooth_on",
            "bluetooth_on;reboot",
            "bluetooth_on\nwifi_on",
        ] {
            let error = StoredSetting::find(bad).unwrap_err();
            assert_eq!(
                error,
                "'key' must be one of: bluetooth_on, wifi_on, airplane_mode_on, screen_brightness."
            );
        }
    }

    #[test]
    fn values_and_their_meaning() {
        let get = |key| StoredSetting::find(key).unwrap();
        let bluetooth = get("bluetooth_on");
        assert_eq!(bluetooth.parse("1\r\n"), Ok(Some("1".into())));
        assert_eq!(bluetooth.parse("null\n"), Ok(None));
        for bad in ["", "Error: secret", "-1", "1 2", "12345678901"] {
            assert_eq!(
                bluetooth.parse(bad),
                Err("could not read the setting 'bluetooth_on'".into())
            );
        }
        assert_eq!(bluetooth.is_on("0"), Some(false));
        assert_eq!(bluetooth.is_on("1"), Some(true));
        assert_eq!(bluetooth.is_on("2"), None);
        assert_eq!(get("wifi_on").is_on("2"), Some(true));
        assert_eq!(get("wifi_on").is_on("3"), Some(false));
        assert_eq!(get("airplane_mode_on").is_on("1"), Some(true));
        assert_eq!(get("screen_brightness").is_on("1"), None);
    }
}
