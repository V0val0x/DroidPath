//! Strict validation for URLs handed to `am start -a VIEW -d '<url>'`.
//!
//! The adb shell joins its arguments and re-parses them with `sh`, so the URL
//! is passed single-quoted. That is only safe because this validator rejects
//! `'` and every other character with meaning to the shell, and it runs
//! before any adb call is made.

/// Maximum accepted URL length in bytes.
pub const MAX_URL_LEN: usize = 2048;

const BLOCKED_SCHEMES: [&str; 5] = ["file", "content", "javascript", "intent", "data"];
const SIMPLE_SCHEMES: [&str; 6] = ["http", "https", "market", "geo", "tel", "mailto"];

/// Validate `raw` and return the trimmed URL, or a human-readable reason.
pub fn validate_open_url(raw: &str) -> Result<String, String> {
    let url = raw.trim();
    if url.is_empty() {
        return Err("Missing 'url' parameter.".to_string());
    }
    if url.len() > MAX_URL_LEN {
        return Err(format!("URL is longer than {MAX_URL_LEN} characters."));
    }

    let mut in_query = false;
    for ch in url.chars() {
        if ch == '?' {
            in_query = true;
        }
        let forbidden = ch.is_whitespace()
            || ch.is_control()
            || matches!(ch, '\'' | '"' | '`' | '$' | ';' | '|' | '<' | '>' | '\\')
            || (ch == '&' && !in_query);
        if forbidden {
            return Err(format!(
                "URL contains a forbidden character ({ch:?}); '&' is only allowed after '?'."
            ));
        }
    }

    let Some(colon) = url.find(':') else {
        return Err("URL must start with a scheme such as https:".to_string());
    };
    let scheme = url[..colon].to_ascii_lowercase();
    let mut chars = scheme.chars();
    let well_formed = chars.next().is_some_and(|c| c.is_ascii_lowercase())
        && chars
            .all(|c| c.is_ascii_lowercase() || c.is_ascii_digit() || matches!(c, '+' | '.' | '-'));
    if !well_formed {
        return Err("URL has a malformed scheme.".to_string());
    }
    if BLOCKED_SCHEMES.contains(&scheme.as_str()) {
        return Err(format!("The '{scheme}' scheme is not allowed."));
    }
    if SIMPLE_SCHEMES.contains(&scheme.as_str()) {
        return Ok(url.to_string());
    }
    let custom_ok = (2..=31).contains(&scheme.len()) && url[colon..].starts_with("://");
    if custom_ok {
        Ok(url.to_string())
    } else {
        Err(format!("Scheme '{scheme}' is not allowed."))
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn accepts_web_and_app_links() {
        assert_eq!(
            validate_open_url(" https://example.com/a?b=1 ").unwrap(),
            "https://example.com/a?b=1"
        );
        assert!(validate_open_url("market://details?id=org.fdroid.fdroid").is_ok());
        assert!(validate_open_url("geo:48.30,14.29").is_ok());
    }

    #[test]
    fn rejects_local_and_script_schemes() {
        for bad in [
            "file:///sdcard/x",
            "content://sms/inbox",
            "javascript:alert(1)",
            "intent:#Intent;end",
            "",
        ] {
            assert!(validate_open_url(bad).is_err(), "{bad}");
        }
    }

    #[test]
    fn rejects_uppercase_blocked_schemes() {
        for bad in [
            "FILE:///x",
            "JavaScript:alert(1)",
            "Content://sms/inbox",
            "INTENT:#Intent;end",
            "DATA:text/html,x",
        ] {
            assert!(validate_open_url(bad).is_err(), "{bad}");
        }
        assert!(validate_open_url("HTTPS://example.com/").is_ok());
    }

    #[test]
    fn test_open_url_rejects_shell_metacharacters() {
        for bad in [
            "https://a.b/'x",
            "https://a.b/;reboot",
            "https://a.b/$(id)",
            "https://a.b/`id`",
            "https://a.b/\nx",
            "https://a.b/ x",
        ] {
            assert!(validate_open_url(bad).is_err(), "{bad:?}");
        }
        for bad in [
            "https://a.b/\"x",
            "https://a.b/|x",
            "https://a.b/<x",
            "https://a.b/>x",
            "https://a.b/\\x",
            "https://a.b/\tx",
        ] {
            assert!(validate_open_url(bad).is_err(), "{bad:?}");
        }
    }

    #[test]
    fn ampersand_only_allowed_after_query_marker() {
        assert!(validate_open_url("https://a.b/x&y=1").is_err());
        assert!(validate_open_url("https://a.b/x&y=1?z=2").is_err());
        assert!(validate_open_url("https://a.b/x?y=1&z=2").is_ok());
    }

    #[test]
    fn rejects_overlong_urls() {
        let ok = format!("https://a.b/{}", "a".repeat(2048 - "https://a.b/".len()));
        assert_eq!(ok.len(), 2048);
        assert!(validate_open_url(&ok).is_ok());
        let long = format!("{ok}a");
        assert!(validate_open_url(&long).is_err());
    }
}
