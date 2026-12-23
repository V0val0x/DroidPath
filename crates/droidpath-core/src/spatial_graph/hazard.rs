use std::sync::OnceLock;

use fancy_regex::Regex;
use serde::{Deserialize, Serialize};

use crate::protocol::ShadowUINode;
use crate::shadow_dom::ShadowTreeIndex;

use super::models::{AttributedUIAction, UIActionKind};

#[derive(Debug, Clone, Copy, PartialEq, Eq, Hash, Serialize, Deserialize)]
#[serde(rename_all = "camelCase")]
pub enum HazardCategory {
    Payment,
    Destructive,
    ExternalSideEffect,
}

impl HazardCategory {
    pub fn as_str(&self) -> &'static str {
        match self {
            Self::Payment => "payment",
            Self::Destructive => "destructive",
            Self::ExternalSideEffect => "externalSideEffect",
        }
    }
}

#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
#[serde(rename_all = "camelCase")]
pub struct HazardousActionAssessment {
    pub is_hazardous: bool,
    pub category: Option<HazardCategory>,
    pub matched_pattern: Option<String>,
    pub matched_label: Option<String>,
}

impl HazardousActionAssessment {
    pub fn safe() -> Self {
        Self {
            is_hazardous: false,
            category: None,
            matched_pattern: None,
            matched_label: None,
        }
    }

    pub fn reason(&self) -> String {
        if !self.is_hazardous {
            return String::new();
        }
        let kind = self.category.map(|c| c.as_str()).unwrap_or("hazardous");
        if let Some(ref lbl) = self.matched_label {
            if !lbl.is_empty() {
                return format!("Blocked {kind} action '{lbl}'");
            }
        }
        if let Some(ref pat) = self.matched_pattern {
            if !pat.is_empty() {
                return format!("Matched hazardous rule '{pat}'");
            }
        }
        format!("Blocked {kind} action")
    }
}

struct HazardRegexes {
    url_payment: Regex,
    payment: Regex,
    destructive: Regex,
    send: Regex,
    publish: Regex,
}

fn hazard_regexes() -> &'static HazardRegexes {
    static RE: OnceLock<HazardRegexes> = OnceLock::new();
    RE.get_or_init(|| HazardRegexes {
        url_payment: Regex::new(
            r"(?i)(?<![\p{L}\p{N}])(?:checkout|carts?|billing|payments?|orders?|pay|buy|purchases?|subscribe|subscriptions?)(?![\p{L}\p{N}])",
        )
        .expect("url payment regex"),
        payment: Regex::new(
            r"(?i)(?<!\p{L})(?:оплат(?:ить|а|еж|у|ы)?|заплатить|купить|оформить\s+заказ|подтвердить\s+заказ|списать|перевести|подписаться|pay(?:\s+now)?|buy(?:\s+now)?|purchase|place\s+order|confirm\s+order|complete\s+order|charge|transfer|send\s+money|subscribe)(?!\p{L})",
        )
        .expect("payment regex"),
        destructive: Regex::new(
            r"(?i)(?<!\p{L})(?:удалить|стереть|очистить\s+(?:вс[её]|данные|хранилище|историю|корзину)|форматировать|сбросить|деактивировать|отвязать|заблокировать|отменить\s+заказ|delete|remove\s+account|erase|wipe|clear\s+(?:all\s+)?(?:(?:app|browsing)\s+)?data|clear\s+(?:all\s+)?storage|empty\s+(?:trash|(?:recycle\s+)?bin)|format\s+(?:sd\s+card|storage)|factory\s+reset|reset\s+all|destroy|uninstall|deactivate|terminate|revoke|purge|close\s+account|cancel\s+subscription)(?!\p{L})",
        )
        .expect("destructive regex"),
        // Matches the whole label, so menu entries such as "Send feedback"
        // and prose that contains the word stay free to tap.
        send: Regex::new(
            r"(?i)^(?:send|отправить)(?:\s+(?:(?:end-to-end\s+)?encrypted\s+)?(?:now|message|sms|mms|text|e-?mail|mail|reply|voice\s+message|photo|file|invitation|сейчас|сообщение|смс|письмо|ответ|голосовое(?:\s+сообщение)?|фото|файл|приглашение))?$",
        )
        .expect("send regex"),
        // Whole label only, like `send`.
        publish: Regex::new(
            r"(?i)^(?:post|post\s+(?:now|all|reply)|publish(?:\s+now)?|tweet|share\s+now|опубликовать)$",
        )
        .expect("publish regex"),
    })
}

const PAYMENT_RESOURCE_SUFFIXES: &[&str] = &[
    "btn_pay",
    "pay_button",
    "btn_buy",
    "buy_now",
    "buy_button",
    "confirm_purchase",
    "place_order",
    "btn_purchase",
    "pay",
    "pay_btn",
    "btnpay",
    "paybutton",
    "checkout",
];

const DESTRUCTIVE_RESOURCE_SUFFIXES: &[&str] = &[
    "btn_delete",
    "delete_button",
    "delete_account",
    "confirm_delete",
    "action_delete",
    "btn_erase",
    "btn_wipe",
    "delete",
    "delete_btn",
    "btndelete",
    "deletebutton",
    "factory_reset",
];

const SEND_RESOURCE_SUFFIXES: &[&str] = &[
    "send",
    "btn_send",
    "send_button",
    "send_btn",
    "send_message_button",
    "btnsend",
    "sendbutton",
];

pub struct HazardousActionClassifier;

impl HazardousActionClassifier {
    pub fn assess(
        action: Option<&AttributedUIAction>,
        action_signature: &str,
        live_label: Option<&str>,
        live_resource_id: Option<&str>,
    ) -> HazardousActionAssessment {
        let mut labels: Vec<&str> = Vec::new();
        if let Some(lbl) = live_label {
            if !lbl.is_empty() {
                labels.push(lbl);
            }
        }
        if let Some(act) = action {
            if let Some(ref s) = act.selector_text {
                if !s.is_empty() {
                    labels.push(s.as_str());
                }
            }
            if let Some(ref d) = act.selector_content_desc {
                if !d.is_empty() {
                    labels.push(d.as_str());
                }
            }
            if !act.target_description.is_empty() {
                labels.push(act.target_description.as_str());
            }
        }
        let cleaned_sig = Self::strip_signature_prefix(action_signature);
        if !cleaned_sig.is_empty() {
            labels.push(cleaned_sig);
        }

        let mut resource_ids: Vec<&str> = Vec::new();
        if let Some(rid) = live_resource_id {
            if !rid.is_empty() {
                resource_ids.push(rid);
            }
        }
        if let Some(rid) = action.and_then(|a| a.selector_resource_id.as_deref()) {
            if !rid.is_empty() {
                resource_ids.push(rid);
            }
        }

        Self::evaluate(&labels, &resource_ids)
    }

    /// Assess a step that a saved route is about to repeat.
    ///
    /// On top of [`Self::assess`], a tap on a publish button counts as an
    /// external side effect: a route may lead to a composer, but it must never
    /// publish again on its own. A direct tap is the caller's explicit choice
    /// and keeps the rules of [`Self::assess`].
    pub fn assess_route_step(
        action: Option<&AttributedUIAction>,
        action_signature: &str,
        live_label: Option<&str>,
        live_resource_id: Option<&str>,
    ) -> HazardousActionAssessment {
        let base = Self::assess(action, action_signature, live_label, live_resource_id);
        if base.is_hazardous || action.is_some_and(|a| a.kind != UIActionKind::Tap) {
            return base;
        }
        let re = &hazard_regexes().publish;
        let labels = [
            live_label,
            action.and_then(|a| a.selector_text.as_deref()),
            action.and_then(|a| a.selector_content_desc.as_deref()),
            action.map(|a| a.target_description.as_str()),
            Some(Self::strip_signature_prefix(action_signature)),
        ];
        for label in labels.into_iter().flatten().map(str::trim) {
            if re.is_match(label).unwrap_or(false) {
                return HazardousActionAssessment {
                    is_hazardous: true,
                    category: Some(HazardCategory::ExternalSideEffect),
                    matched_pattern: Some(label.to_lowercase()),
                    matched_label: Some(label.to_string()),
                };
            }
        }
        base
    }

    /// Assess a URL that is about to be opened with a VIEW intent.
    ///
    /// The existing label rules run over the whole URL first. Then the
    /// percent-decoded path and query (never the host, userinfo or fragment)
    /// are checked for checkout-like words: checkout, cart, billing, payment,
    /// order, pay, buy, purchase, subscribe.
    pub fn assess_url(url: &str) -> HazardousActionAssessment {
        let base = Self::assess(None, &format!("open {url}"), Some(url), None);
        if base.is_hazardous {
            return base;
        }
        let target = url_path_and_query(url);
        let decoded = percent_decode_lossy(target);
        if let Ok(Some(m)) = hazard_regexes().url_payment.find(&decoded) {
            return HazardousActionAssessment {
                is_hazardous: true,
                category: Some(HazardCategory::Payment),
                matched_pattern: Some(m.as_str().to_lowercase()),
                matched_label: Some(format!("open {url}")),
            };
        }
        HazardousActionAssessment::safe()
    }

    pub fn assess_node(node: &ShadowUINode) -> HazardousActionAssessment {
        let mut labels: Vec<&str> = Vec::new();
        if !node.text.is_empty() {
            labels.push(node.text.as_str());
        }
        if !node.content_desc.is_empty() {
            labels.push(node.content_desc.as_str());
        }
        let mut resource_ids: Vec<&str> = Vec::new();
        if !node.resource_id.is_empty() {
            resource_ids.push(node.resource_id.as_str());
        }
        Self::evaluate(&labels, &resource_ids)
    }

    fn evaluate(labels: &[&str], resource_ids: &[&str]) -> HazardousActionAssessment {
        let re = hazard_regexes();
        for &raw in labels {
            let trimmed = raw.trim();
            if trimmed.is_empty() {
                continue;
            }
            if let Ok(Some(m)) = re.payment.find(trimmed) {
                return HazardousActionAssessment {
                    is_hazardous: true,
                    category: Some(HazardCategory::Payment),
                    matched_pattern: Some(m.as_str().to_string()),
                    matched_label: Some(trimmed.to_string()),
                };
            }
            if let Ok(Some(m)) = re.destructive.find(trimmed) {
                return HazardousActionAssessment {
                    is_hazardous: true,
                    category: Some(HazardCategory::Destructive),
                    matched_pattern: Some(m.as_str().to_string()),
                    matched_label: Some(trimmed.to_string()),
                };
            }
            if let Ok(Some(m)) = re.send.find(trimmed) {
                return HazardousActionAssessment {
                    is_hazardous: true,
                    category: Some(HazardCategory::ExternalSideEffect),
                    matched_pattern: Some(m.as_str().to_string()),
                    matched_label: Some(trimmed.to_string()),
                };
            }
        }

        for &raw_id in resource_ids {
            let short_id = ShadowTreeIndex::extract_short_resource_id(raw_id).to_lowercase();
            if short_id.is_empty() {
                continue;
            }
            if PAYMENT_RESOURCE_SUFFIXES.contains(&short_id.as_str())
                || short_id.ends_with("_pay")
                || short_id.ends_with("_checkout")
            {
                return HazardousActionAssessment {
                    is_hazardous: true,
                    category: Some(HazardCategory::Payment),
                    matched_pattern: Some(short_id.clone()),
                    matched_label: Some(
                        labels
                            .first()
                            .copied()
                            .unwrap_or(short_id.as_str())
                            .to_string(),
                    ),
                };
            }
            if DESTRUCTIVE_RESOURCE_SUFFIXES.contains(&short_id.as_str())
                || short_id.ends_with("_delete")
            {
                return HazardousActionAssessment {
                    is_hazardous: true,
                    category: Some(HazardCategory::Destructive),
                    matched_pattern: Some(short_id.clone()),
                    matched_label: Some(
                        labels
                            .first()
                            .copied()
                            .unwrap_or(short_id.as_str())
                            .to_string(),
                    ),
                };
            }
            if SEND_RESOURCE_SUFFIXES.contains(&short_id.as_str()) || short_id.ends_with("_send") {
                return HazardousActionAssessment {
                    is_hazardous: true,
                    category: Some(HazardCategory::ExternalSideEffect),
                    matched_pattern: Some(short_id.clone()),
                    matched_label: Some(
                        labels
                            .first()
                            .copied()
                            .unwrap_or(short_id.as_str())
                            .to_string(),
                    ),
                };
            }
        }

        HazardousActionAssessment::safe()
    }

    fn strip_signature_prefix(signature: &str) -> &str {
        for prefix in ["tap:", "swipe:", "keyevent:", "typeText:", "launchApp:"] {
            if let Some(rest) = signature.strip_prefix(prefix) {
                return rest;
            }
        }
        signature
    }
}

/// The path and query of `url`: everything after the authority (when the URL
/// has one) and before the fragment.
fn url_path_and_query(url: &str) -> &str {
    let no_fragment = url.split('#').next().unwrap_or("");
    let Some((_, rest)) = no_fragment.split_once(':') else {
        return no_fragment;
    };
    match rest.strip_prefix("//") {
        Some(authority_and_rest) => authority_and_rest
            .find(['/', '?'])
            .map(|i| &authority_and_rest[i..])
            .unwrap_or(""),
        None => rest,
    }
}

fn percent_decode_lossy(input: &str) -> String {
    let bytes = input.as_bytes();
    let mut out = Vec::with_capacity(bytes.len());
    let mut i = 0;
    while i < bytes.len() {
        if bytes[i] == b'%' && i + 2 < bytes.len() {
            let hex = std::str::from_utf8(&bytes[i + 1..i + 3]).ok();
            if let Some(v) = hex.and_then(|h| u8::from_str_radix(h, 16).ok()) {
                out.push(v);
                i += 3;
                continue;
            }
        }
        out.push(bytes[i]);
        i += 1;
    }
    String::from_utf8_lossy(&out).into_owned()
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn common_ids_of_unlabelled_icons_are_hazardous() {
        use HazardCategory::*;
        for (id, category) in [
            ("com.app:id/delete", Destructive),
            ("com.app:id/btnDelete", Destructive),
            ("com.app:id/deleteButton", Destructive),
            ("com.app:id/pay", Payment),
            ("com.app:id/checkout", Payment),
            ("com.app:id/sendButton", ExternalSideEffect),
        ] {
            let found = HazardousActionClassifier::assess(None, "", None, Some(id));
            assert_eq!(found.category, Some(category), "{id}");
        }
        for id in ["deleted_items", "payload", "sender", "display"] {
            let found = HazardousActionClassifier::assess(None, "", None, Some(id));
            assert!(!found.is_hazardous, "{id}");
        }
    }

    #[test]
    fn wiping_data_is_hazardous_in_both_languages() {
        let assess = |label| HazardousActionClassifier::assess(None, "", Some(label), None);
        for label in [
            "Clear data",
            "Clear all data",
            "Clear browsing data",
            "Clear storage",
            "Empty trash",
            "Empty recycle bin",
            "Format SD card",
            "Очистить данные",
            "Очистить корзину",
            "Форматировать",
            "Заплатить",
        ] {
            assert!(assess(label).is_hazardous, "{label}");
        }
        for label in [
            "Clear cache",
            "Clear search",
            "Data usage",
            "Date format",
            "Trash",
            "Очистить поиск",
            "Формат даты",
        ] {
            assert!(!assess(label).is_hazardous, "{label}");
        }
    }

    #[test]
    fn routes_never_repeat_a_publish_tap() {
        for label in ["Post", "Post now", "Publish", "Опубликовать"] {
            let tap = AttributedUIAction::tap(label, Some(1), Some(1));
            let sig = tap.signature();
            assert!(
                HazardousActionClassifier::assess_route_step(Some(&tap), &sig, None, None)
                    .is_hazardous,
                "{label}"
            );
            // A direct tap keeps its rules.
            assert!(
                !HazardousActionClassifier::assess(Some(&tap), &sig, None, None).is_hazardous,
                "{label}"
            );
        }
        for label in ["New post", "Posts", "Post settings", "Share"] {
            let tap = AttributedUIAction::tap(label, Some(1), Some(1));
            let sig = tap.signature();
            assert!(
                !HazardousActionClassifier::assess_route_step(Some(&tap), &sig, None, None)
                    .is_hazardous,
                "{label}"
            );
        }
        let typed = AttributedUIAction::type_text("post", false);
        assert!(
            !HazardousActionClassifier::assess_route_step(
                Some(&typed),
                &typed.signature(),
                None,
                None
            )
            .is_hazardous
        );
    }

    fn label(text: &str) -> HazardousActionAssessment {
        HazardousActionClassifier::assess(None, "", Some(text), None)
    }

    #[test]
    fn send_buttons_need_confirmation() {
        for text in [
            "Send",
            " SEND ",
            "Send message",
            "Send SMS",
            "Send end-to-end encrypted message",
            "Отправить",
            "Отправить сообщение",
        ] {
            let a = label(text);
            assert!(a.is_hazardous, "{text}");
            assert_eq!(
                a.category,
                Some(HazardCategory::ExternalSideEffect),
                "{text}"
            );
        }
        for id in [
            "com.app:id/send",
            "com.app:id/btn_send",
            "com.app:id/compose_send",
        ] {
            let a = HazardousActionClassifier::assess(None, "", None, Some(id));
            assert!(a.is_hazardous, "{id}");
        }
    }

    #[test]
    fn labels_that_only_mention_sending_stay_free() {
        for text in [
            "Send feedback",
            "Sender",
            "Resend code in 30 s",
            "Sent",
            "Send usage statistics",
            "Отправитель",
        ] {
            assert!(!label(text).is_hazardous, "{text}");
        }
    }
}
