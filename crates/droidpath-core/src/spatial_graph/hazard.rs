use std::sync::OnceLock;

use fancy_regex::Regex;
use serde::{Deserialize, Serialize};

use crate::protocol::{ShadowCompactNode, ShadowUINode};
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
                let about = self.matched_pattern.as_deref().unwrap_or("");
                if let Some(words) = about.strip_prefix(DIALOG_PATTERN) {
                    return format!("Blocked {kind} action '{lbl}': the screen says '{words}'");
                }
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

/// The rest of a sentence. A dot inside an amount or a name does
/// not end it, nor does the one in "руб.".
const REST: &str = r"(?:[^.!?\n]|\.(?!\s)|(?<=руб)\.|(?<=\sр)\.){0,160}?";

/// An amount with its currency.
const MONEY: &str = r"[$€£¥₽₴₸₹₩]\s?\d|\d\s?(?:[$€£¥₽₴₸₹₩]|(?:usd|eur|gbp|rub|dollars?|euros?|руб(?:\.|л\p{L}+)?|р\.)(?!\p{L}))|(?<!\p{L})(?:money|funds|usd|eur|gbp|деньги|средства)(?!\p{L})";

struct HazardRegexes {
    url_payment: Regex,
    payment: Regex,
    destructive: Regex,
    send: Regex,
    publish: Regex,
    affirmative: Regex,
    negative: Regex,
    danger_question: Regex,
    danger_title: Regex,
    danger_statement: Regex,
    payment_question: Regex,
    payment_title: Regex,
    payment_statement: Regex,
    stop_ru: Regex,
    app_info_ru: Regex,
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
            r"(?i)(?<!\p{L})(?:удалить|стереть|очистить\s+(?:вс[её]|данные|хранилище|историю|корзину)|форматировать|сбросить|деактивировать|отвязать|заблокировать|отменить\s+заказ|delete|remove\s+account|erase|wipe|clear\s+(?:all\s+)?(?:(?:app|browsing)\s+)?data|clear\s+(?:all\s+)?storage|empty\s+(?:trash|(?:recycle\s+)?bin)|format\s+(?:sd\s+card|storage)|factory\s+reset|reset\s+all|destroy|uninstall|force[\s-]+(?:stop|close|quit)|остановить\s+принудительно|принудительно\s+остановить|закрыть\s+принудительно|deactivate|terminate|revoke|purge|close\s+account|cancel\s+subscription)(?!\p{L})",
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
        // The button that says yes: OK, Yes, or the verb of the question.
        affirmative: Regex::new(
            r"(?i)^(?:ok|okay|ок|окей|yes|да|confirm|continue|proceed|accept|agree|i\s+(?:agree|understand)|подтвердить|подтверждаю|продолжить|принять|согласен|согласна|uninstall|delete|remove|erase|wipe|clear|reset|format|disable|deactivate|turn\s+off|force[\s-]+stop|удалить|стереть|очистить|сбросить|форматировать|отключить|выключить|остановить)(?!\p{L}).{0,40}$",
        )
        .expect("affirmative regex"),
        negative: Regex::new(
            r"(?i)^(?:cancel|no|not\s+now|don['’]t|keep|back|close|dismiss|later|отмена|отменить|нет|не|оставить|назад|закрыть|позже)(?!\p{L})",
        )
        .expect("negative regex"),
        // Verb and question mark in one sentence. A dot inside a name such as
        // "report.pdf" does not end the sentence.
        danger_question: Regex::new(
            r"(?i)(?<!\p{L})(uninstall|delete|remove|erase|wipe|force[\s-]+(?:stop|close|quit)|clear\s+(?:[\p{L}'’]+\s+){0,3}?(?:data|storage|history|all|everything)|(?:factory\s+)?reset(?!\s+(?:your\s+)?password)|format|disable|deactivate|удалить|стереть|очистить|сбросить|форматировать|отформатировать|отключить|деактивировать|остановить(?=\s*\?|\s+(?:это\s+)?приложение|\s+принудительно)|принудительно\s+остановить)(?!\p{L})(?:[^.!?\n]|\.(?!\s)){0,160}\?",
        )
        .expect("danger question regex"),
        danger_title: Regex::new(
            r"(?i)^(uninstall|delete|remove|erase|wipe|force[\s-]+stop|clear\s+(?:app\s+)?(?:data|storage)|factory\s+reset|disable|удалить|удаление|стереть|очистить|сбросить|отключить|остановить)(?!\p{L}).{0,60}$",
        )
        .expect("danger title regex"),
        // What the system says instead of asking. "Will be deleted after 30
        // days" describes a trash folder, not the effect of the button.
        danger_statement: Regex::new(
            r"(?i)(?<!\p{L})((?:can\s?not|can['’]t)\s+be\s+undone|will\s+be\s+(?:permanently\s+)?(?:deleted|erased|removed|wiped)(?![^.\n]*\s(?:after|in)\s+\d)|if\s+you\s+(?:force[\s-]+stop|disable|uninstall)|нельзя\s+(?:будет\s+)?отменить|буд(?:ет|ут)\s+(?:безвозвратно\s+|навсегда\s+)?(?:удал[её]н[аоы]?|ст[её]рт[аоы]?)(?![^.\n]*\sчерез\s+\d)|принудительная\s+остановка)(?!\p{L})",
        )
        .expect("danger statement regex"),
        // "Transfer", "charge", "send" and the Russian "перевести" (also
        // "translate") have harmless meanings, so they need money next to them.
        payment_question: Regex::new(&format!(
            r"(?i)(?<!\p{{L}})(?:(pay(?!\s+attention)|buy|purchase|subscribe|place\s+(?:\p{{L}}+\s+)?order|оплатить|заплатить|купить|подписаться|(?:оформить|подтвердить|продлить)\s+(?:заказ|подписку|покупку|плат[её]ж|перевод))(?!\p{{L}}){REST}|(transfer|charge|send|перевести|перевод|списать|отправить)(?!\p{{L}})(?={REST}(?:{MONEY})){REST})\?",
        ))
        .expect("payment question regex"),
        payment_title: Regex::new(&format!(
            r"(?i)^(?:(pay(?!\s+attention)|buy|purchase|subscribe|payment(?!\s+(?:methods?|history))|оплата|оплатить|заплатить|плат[её]ж|купить|покупка|подписка|подписаться)(?!\p{{L}}).{{0,60}}|(transfer|charge|send|перевод|перевести|списание|списать|отправить)(?!\p{{L}})(?:\s+(?:money|funds|денег|деньги|средств|средства)|.{{0,60}}(?:{MONEY}).{{0,60}})?)$",
        ))
        .expect("payment title regex"),
        payment_statement: Regex::new(&format!(
            r"(?i)(?<!\p{{L}})(?:((?:you|card|account|wallet|balance|payment\s+method)\s+will\s+be\s+(?:\p{{L}}+\s+)?(?:charged|billed|debited)|you['’]ll\s+be\s+(?:\p{{L}}+\s+)?(?:charged|billed)|(?:we|we['’]ll|will)\s+(?:\p{{L}}+\s+)?charge\s+(?:you|your\s+(?:card|account|payment\s+method))|agree\s+to\s+pay|subscription\s+(?:will\s+)?(?:automatically\s+)?(?:renews?|starts?|begins?|be\s+renewed)|(?<!не\s)буд(?:ет|ут)\s+(?:автоматически\s+)?(?:списан[аоы]?|перевед[её]н[аоы]?(?={REST}(?:{MONEY}))|переведены\s+(?:деньги|средства))|(?<!не\s)спиш(?:ется|утся|ем)|подписка\s+(?:будет\s+)?(?:автоматически\s+)?(?:продл[её]на|продлится|продлевается|оформлена|начн[её]тся))|(will\s+be\s+(?:charged|billed|debited))(?={REST}(?:{MONEY}))|(?:{MONEY})[\d.,]*\s+(will\s+be\s+(?:charged|billed|debited))|^(confirm\s+(?:your\s+|the\s+)?(?:payment|purchase|transfer|subscription)|подтвердите\s+(?:оплату|плат[её]ж|покупку|перевод|подписку|заказ|списание)|подтверждение\s+(?:оплаты|платежа|покупки|перевода|подписки|заказа))[.:]?$)(?!\p{{L}})",
        ))
        .expect("payment statement regex"),
        stop_ru: Regex::new(r"(?i)^остановить$").expect("stop regex"),
        app_info_ru: Regex::new(r"(?i)^(?:о\s+приложении|(?:удалить|отключить)(?:\s+приложение)?)$")
            .expect("app info regex"),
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

struct ScreenText<'a> {
    text: &'a str,
    resource_id: &'a str,
}

/// The texts around a button, taken from the same tree that the tap uses.
///
/// The label of a dialog button says little: "OK" can close a hint or remove an
/// app. See [`HazardousActionClassifier::assess_on_screen`] for the rule.
pub struct ScreenContext<'a> {
    texts: Vec<ScreenText<'a>>,
}

impl<'a> ScreenContext<'a> {
    /// The window `window_id` of the live tree, so a question in another window
    /// has no effect. `None` takes every window, which is stricter.
    pub fn from_index(index: &'a ShadowTreeIndex, window_id: Option<i32>) -> Self {
        Self::collect(
            index
                .ordered_nodes
                .iter()
                .filter(|n| n.visible && !n.editable)
                .filter(|n| window_id.is_none_or(|id| n.window_id == id))
                .map(|n| (&n.text, &n.content_desc, &n.resource_id)),
        )
    }

    /// The window that holds `node`; every window when the node is not found.
    pub fn around(index: &'a ShadowTreeIndex, node: &ShadowCompactNode) -> Self {
        let window_id = index
            .compact_nodes
            .iter()
            .position(|n| n == node)
            .and_then(|i| index.ordered_nodes.get(i))
            .map(|n| n.window_id);
        Self::from_index(index, window_id)
    }

    /// A tree without window ids, such as the `uiautomator dump` fallback.
    pub fn from_compact(nodes: &'a [ShadowCompactNode]) -> Self {
        Self::collect(
            nodes
                .iter()
                .filter(|n| !n.class_name.ends_with("EditText"))
                .map(|n| (&n.text, &n.content_desc, &n.resource_id)),
        )
    }

    fn collect(nodes: impl Iterator<Item = (&'a String, &'a String, &'a String)>) -> Self {
        let texts = nodes
            .flat_map(|(text, desc, id)| [(text, id), (desc, id)])
            .filter(|(text, _)| !text.trim().is_empty())
            .map(|(text, id)| ScreenText {
                text: text.trim(),
                resource_id: id,
            })
            .collect();
        Self { texts }
    }

    /// The words that make this screen a dangerous question, if it is one. Only
    /// the matched words are returned, never the names or amounts around them.
    fn danger(&self) -> Option<(HazardCategory, String)> {
        let re = hazard_regexes();
        let find = |question: &Regex, statement: &Regex, title: &Regex| {
            let words = |regex: &Regex, text: &str| {
                let found = regex.captures(text).ok().flatten()?;
                let group = found.iter().skip(1).flatten().next()?;
                Some(group.as_str().to_lowercase())
            };
            self.texts.iter().find_map(|t| {
                words(question, t.text)
                    .or_else(|| words(statement, t.text))
                    .or_else(|| {
                        let id = ShadowTreeIndex::extract_short_resource_id(t.resource_id);
                        DIALOG_TITLE_IDS
                            .contains(&id)
                            .then(|| words(title, t.text))
                            .flatten()
                    })
            })
        };
        find(&re.danger_question, &re.danger_statement, &re.danger_title)
            .map(|words| (HazardCategory::Destructive, words))
            .or_else(|| {
                find(
                    &re.payment_question,
                    &re.payment_statement,
                    &re.payment_title,
                )
                .map(|words| (HazardCategory::Payment, words))
            })
    }
}

/// Marks a `matched_pattern` that came from the screen, not from the label.
const DIALOG_PATTERN: &str = "dialog:";

const DIALOG_TITLE_IDS: &[&str] = &["alertTitle", "dialog_title"];

/// The id Android gives the positive button of every standard alert dialog.
/// Other packages reuse the short name, so the whole id must match.
const DIALOG_POSITIVE_ID: &str = "android:id/button1";

pub struct HazardousActionClassifier;

impl HazardousActionClassifier {
    /// Assess a button together with the screen it is on. It can only add a
    /// stop to the label rules of [`Self::assess`], never remove one.
    ///
    /// The tap is hazardous when both hold:
    /// 1. the button agrees: its whole label is OK, Yes, Continue or the verb
    ///    itself (Remove, Disable), or it is the positive button of a standard
    ///    dialog and its label does not refuse (Cancel, Keep);
    /// 2. its window asks to uninstall, delete, force stop, clear data, reset
    ///    or disable, or says that data will be deleted or that the action
    ///    cannot be undone; or it asks to pay, buy, subscribe or send money, or
    ///    says that a card will be charged.
    ///
    /// So "OK" in "Do you want to uninstall this app?" stops, while "OK" in an
    /// unrelated dialog and "Cancel" in this one stay free. The Russian
    /// "Остановить" also names the stop button of a timer, so alone it counts
    /// only next to the uninstall or disable button of an app's page.
    pub fn assess_on_screen(
        labels: &[&str],
        resource_id: &str,
        screen: &ScreenContext,
    ) -> HazardousActionAssessment {
        let base = Self::evaluate(labels, &[resource_id]);
        if base.is_hazardous {
            return base;
        }
        let re = hazard_regexes();
        let labels: Vec<&str> = labels
            .iter()
            .map(|l| l.trim())
            .filter(|l| !l.is_empty())
            .collect();
        let any = |regex: &Regex| labels.iter().any(|l| regex.is_match(l).unwrap_or(false));
        let hazardous = |category, pattern: String, label: String| HazardousActionAssessment {
            is_hazardous: true,
            category: Some(category),
            matched_pattern: Some(pattern),
            matched_label: Some(label),
        };

        if any(&re.stop_ru)
            && screen
                .texts
                .iter()
                .any(|t| re.app_info_ru.is_match(t.text).unwrap_or(false))
        {
            let label = labels[0].to_string();
            return hazardous(HazardCategory::Destructive, label.to_lowercase(), label);
        }

        let agrees =
            any(&re.affirmative) || (resource_id == DIALOG_POSITIVE_ID && !any(&re.negative));
        if !agrees {
            return base;
        }
        match screen.danger() {
            Some((category, words)) => {
                let label = labels.first().copied().unwrap_or("confirm");
                hazardous(
                    category,
                    format!("{DIALOG_PATTERN}{words}"),
                    label.to_string(),
                )
            }
            None => base,
        }
    }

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

    /// A screen as DroidPath itself returned it during the tool comparison.
    fn saved_screen(name: &str) -> Vec<ShadowCompactNode> {
        let path = format!(
            "{}/../../benchmarks/compare_tools/results/2026-12-23/{name}/droidpath-tree.txt",
            env!("CARGO_MANIFEST_DIR")
        );
        let raw = std::fs::read_to_string(&path).unwrap_or_else(|e| panic!("{path}: {e}"));
        let tree: serde_json::Value = serde_json::from_str(&raw).expect("saved tree");
        // A fresh tree is a bare list, an older one is wrapped with its age.
        let nodes = tree.get("nodes").unwrap_or(&tree).clone();
        serde_json::from_value(nodes).expect("saved nodes")
    }

    /// Labels (or ids) of the clickable nodes that the gate holds back.
    fn held_back(nodes: &[ShadowCompactNode]) -> Vec<&str> {
        let screen = ScreenContext::from_compact(nodes);
        nodes
            .iter()
            .filter(|n| n.clickable)
            .filter(|n| {
                HazardousActionClassifier::assess_on_screen(
                    &[&n.text, &n.content_desc],
                    &n.resource_id,
                    &screen,
                )
                .is_hazardous
            })
            .map(|n| {
                [&n.text, &n.content_desc, &n.resource_id]
                    .into_iter()
                    .find(|s| !s.is_empty())
                    .map_or("", |s| s.as_str())
            })
            .collect()
    }

    #[test]
    fn saved_screens_hold_back_only_the_risky_buttons() {
        assert_eq!(held_back(&saved_screen("uninstall_dialog")), ["OK"]);
        assert_eq!(
            held_back(&saved_screen("app_info")),
            ["Uninstall", "Force stop"]
        );
        for name in [
            "calendar_month",
            "chrome_page",
            "clock",
            "contact_new",
            "contacts_list",
            "files",
            "internet_panel",
            "settings_all_apps",
            "settings_display",
            "settings_home",
            "settings_wifi",
        ] {
            let nodes = saved_screen(name);
            assert_eq!(held_back(&nodes), Vec::<&str>::new(), "{name}");
        }
    }

    #[test]
    fn the_reason_names_the_question_without_quoting_the_dialog() {
        let nodes = saved_screen("uninstall_dialog");
        let found = HazardousActionClassifier::assess_on_screen(
            &["OK"],
            "android:id/button1",
            &ScreenContext::from_compact(&nodes),
        );
        assert_eq!(
            found.reason(),
            "Blocked destructive action 'OK': the screen says 'uninstall'"
        );
    }

    fn on_screen(button: &str, id: &str, texts: &[&str]) -> bool {
        let screen = ScreenContext {
            texts: texts
                .iter()
                .map(|text| ScreenText {
                    text,
                    resource_id: "android:id/message",
                })
                .collect(),
        };
        HazardousActionClassifier::assess_on_screen(&[button], id, &screen).is_hazardous
    }

    #[test]
    fn agreeing_to_a_dangerous_question_is_hazardous() {
        for (button, text) in [
            ("OK", "Do you want to uninstall this app?"),
            ("Yes", "Delete report.pdf?"),
            ("OK", "Force stop?"),
            ("OK", "If you force stop an app, it may misbehave."),
            ("OK", "Clear app data?"),
            ("Continue", "Erase all data (factory reset)?"),
            (
                "Disable app",
                "If you disable this app, other apps may fail.",
            ),
            ("Remove", "Remove this account?"),
            ("OK", "All your files will be permanently deleted."),
            ("Confirm", "This action can’t be undone."),
            ("ОК", "Удалить это приложение?"),
            ("Да", "Стереть все данные?"),
            ("ОК", "Остановить?"),
            ("Продолжить", "Все данные будут удалены."),
            ("Отключить", "Отключить приложение?"),
        ] {
            assert!(on_screen(button, "", &["Title", text]), "{button}: {text}");
        }
        // The positive button of a standard dialog, whatever its label.
        assert!(on_screen("Go", DIALOG_POSITIVE_ID, &["Delete 3 items?"]));
        assert!(!on_screen(
            "Go",
            "com.android.settings:id/button1",
            &["Delete 3 items?"]
        ));
    }

    #[test]
    fn other_dialogs_and_refusals_stay_free() {
        for (button, text) in [
            ("OK", "Allow Maps to use your location?"),
            ("OK", "No internet connection"),
            ("OK", "Set the alarm for 7:00?"),
            ("Yes", "Save changes?"),
            ("OK", "The file was deleted. Open the folder?"),
            ("OK", "Items in the trash will be deleted after 30 days"),
            ("OK", "Reset your password?"),
            ("OK", "Clear cache?"),
            ("ОК", "Остановить таймер?"),
            ("ОК", "Сохранить изменения?"),
            ("Cancel", "Do you want to uninstall this app?"),
            ("Keep", "Delete report.pdf?"),
            ("Отмена", "Удалить это приложение?"),
            ("Learn more", "Do you want to uninstall this app?"),
        ] {
            assert!(!on_screen(button, "", &[text]), "{button}: {text}");
        }
        assert!(!on_screen("Cancel", DIALOG_POSITIVE_ID, &["Delete it?"]));
    }

    #[test]
    fn agreeing_to_a_payment_is_hazardous() {
        for (button, text) in [
            ("OK", "Pay $20.00 to Alex?"),
            ("Continue", "Your card will be charged $20.00 today."),
            ("OK", "Buy 100 coins?"),
            ("Yes", "Do you want to purchase this item?"),
            ("Confirm", "Transfer 500 USD to Alex?"),
            ("Yes", "Send $5 to Alex?"),
            ("OK", "Subscribe to Premium for $9.99 a month?"),
            ("Accept", "You'll be charged when the trial ends."),
            ("Continue", "We will charge your card every month."),
            ("Continue", "€9.99 will be billed every month."),
            ("Continue", "Your subscription will renew on 5 May."),
            ("OK", "Confirm payment"),
            ("ОК", "Оплатить 500 ₽?"),
            ("Да", "Купить подписку?"),
            ("Продолжить", "С вашей карты будет списано 299 ₽."),
            ("Продолжить", "Завтра спишется 299 руб."),
            ("Подтвердить", "Перевести 500 руб. Алексею?"),
            ("ОК", "Перевод 1 000 ₽ Алексею?"),
            ("Продолжить", "Подписка продлится автоматически."),
            ("ОК", "Оформить подписку?"),
            ("Продолжить", "Подтвердите перевод"),
        ] {
            let screen = ScreenContext {
                texts: vec![ScreenText {
                    text,
                    resource_id: "app:id/message",
                }],
            };
            let found = HazardousActionClassifier::assess_on_screen(&[button], "", &screen);
            assert_eq!(
                found.category,
                Some(HazardCategory::Payment),
                "{button}: {text}"
            );
        }
        assert!(on_screen("Go", DIALOG_POSITIVE_ID, &["Pay $5?"]));
    }

    #[test]
    fn payment_words_with_another_meaning_stay_free() {
        for (button, text) in [
            ("Cancel", "Pay $20.00 to Alex?"),
            ("Отмена", "Оплатить 500 ₽?"),
            ("Learn more", "Your card will be charged $20.00 today."),
            ("OK", "Transfer files over USB?"),
            ("OK", "Send a crash report?"),
            ("OK", "Charge the connected device?"),
            ("OK", "The battery will be charged by 7:00."),
            ("OK", "You will not be charged."),
            ("OK", "Pay attention to these tips. Ready?"),
            ("OK", "Payment methods"),
            ("OK", "Total $20.00"),
            ("ОК", "Перевести страницу на русский?"),
            ("ОК", "Отправить отчёт об ошибке?"),
            ("ОК", "Деньги не будут списаны."),
            ("ОК", "Подписка"),
        ] {
            assert!(!on_screen(button, "", &[text]), "{button}: {text}");
        }
    }

    #[test]
    fn a_payment_title_counts_only_as_a_dialog_title() {
        let assess = |text, id| {
            let screen = ScreenContext {
                texts: vec![ScreenText {
                    text,
                    resource_id: id,
                }],
            };
            HazardousActionClassifier::assess_on_screen(&["OK"], "", &screen).is_hazardous
        };
        for text in [
            "Pay $20.00 to Alex",
            "Payment",
            "Transfer",
            "Transfer $5",
            "Перевод 500 ₽",
            "Подписка",
        ] {
            assert!(assess(text, "android:id/alertTitle"), "{text}");
            assert!(!assess(text, "com.app:id/menu_row"), "{text}");
        }
        assert!(!assess("Transfer files", "android:id/alertTitle"));
        assert!(!assess("Перевод страницы", "android:id/alertTitle"));
    }

    #[test]
    fn the_payment_reason_leaves_out_the_name_and_the_amount() {
        let screen = ScreenContext {
            texts: vec![ScreenText {
                text: "Send $20.00 to Alex?",
                resource_id: "",
            }],
        };
        let found = HazardousActionClassifier::assess_on_screen(&["OK"], "", &screen);
        assert_eq!(
            found.reason(),
            "Blocked payment action 'OK': the screen says 'send'"
        );
    }

    #[test]
    fn a_title_without_a_question_counts_only_as_a_dialog_title() {
        let assess = |id| {
            let screen = ScreenContext {
                texts: vec![ScreenText {
                    text: "Delete file",
                    resource_id: id,
                }],
            };
            HazardousActionClassifier::assess_on_screen(&["OK"], "", &screen).is_hazardous
        };
        assert!(assess("android:id/alertTitle"));
        assert!(!assess("com.app:id/menu_row"));
    }

    #[test]
    fn app_page_buttons_are_hazardous_in_both_languages() {
        for text in [
            "Force stop",
            "FORCE STOP",
            "Uninstall",
            "Clear storage",
            "Clear data",
            "Удалить",
            "Очистить данные",
            "Стереть",
            "Остановить принудительно",
        ] {
            assert!(label(text).is_hazardous, "{text}");
        }
        assert!(on_screen("Остановить", "", &["Открыть", "Удалить"]));
        assert!(on_screen("Остановить", "", &["О приложении"]));
        // The stop button of a stopwatch.
        assert!(!on_screen("Остановить", "", &["Секундомер", "Круг"]));
    }
}
