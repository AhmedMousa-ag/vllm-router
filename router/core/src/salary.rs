//! Block rule: salary words in what the user wrote.

use std::sync::LazyLock;

use pyo3::prelude::*;
use pyo3::types::{PyDict, PyList, PyString};
use regex::Regex;

use crate::{countries, get_truthy, to_text};

// Not \b: in Rust it counts accents and invisible joiners as letters, so "salary" followed
// by an invisible character would not match.
static SALARY: LazyLock<Regex> = LazyLock::new(|| {
    Regex::new(
        r"(?xi)
        (?:^|[^\p{L}\p{N}_])
        (?: salar(?:y|ies) | payrolls? | pay[\s-]?(?:slips?|che(?:ck|que)s?|grades?|stubs?|packages?|raises?|rises?)
          | wages? | earn(?:s|ed|ing|ings)? | income | compensation | gets?\s+paid | getting\s+paid
          | how\s+much\s+(?:do|does|did|would)\s+(?:\S+\s+){1,4}?make
          | remuneration | r[ée]mun[ée]ration | salarios? | sueldos? | n[oó]minas? | ingresos?
          | cu[aá]nto\s+gana(?:n|s)? | salaires? | revenus? | combien\s+gagne(?:nt|s)? )
        (?:$|[^\p{L}\p{N}_])
        | راتب | رواتب | مرتبات | (?:بي|بت|ي|ت)قبض\s+(?:كام|كم)",
    )
    .expect("valid pattern")
});

/// Words that only some countries use. Whole words, because مرتبط ("linked") contains مرتب;
/// Arabic writes "and", "the", "his" and the like as part of the word.
static COUNTRY_SALARY: LazyLock<Regex> = LazyLock::new(|| {
    let words: Vec<_> = countries::salary_words().collect();
    Regex::new(&format!(
        r"(?i)(?:^|[^\p{{L}}\p{{N}}_])[وف]?[بلك]?(?:ال|ل)?(?:{})(?:ي|ك|ه|ها|هم|كم|نا)?(?:$|[^\p{{L}}\p{{N}}_])",
        words.join("|")
    ))
    .expect("valid pattern")
});

/// True if the text has a salary word (English, Spanish, French, Arabic, Somali or Comorian).
#[pyfunction]
pub fn asks_for_salary(text: &Bound<'_, PyString>) -> bool {
    let text = text.to_string_lossy();
    SALARY.is_match(&text) || COUNTRY_SALARY.is_match(&text)
}

/// Text of a message: a plain string, or a list of parts.
fn content_text(content: &Bound<'_, PyAny>) -> PyResult<String> {
    if content.is_instance_of::<PyString>() {
        return to_text(content);
    }
    let Ok(parts) = content.cast::<PyList>() else {
        return Ok(String::new());
    };
    let mut texts = Vec::new();
    for part in parts {
        if part.is_instance_of::<PyString>() {
            texts.push(to_text(&part)?);
        } else if part.is_instance_of::<PyDict>() {
            let text = get_truthy(&part, "text")?;
            texts.push(text.map_or(Ok(String::new()), |t| to_text(&t))?);
        }
    }
    Ok(texts.join("\n"))
}

/// What the user wrote, oldest first (chat messages, or a text-completion prompt).
#[pyfunction]
pub fn user_texts(data: &Bound<'_, PyAny>) -> PyResult<Vec<String>> {
    let mut texts = Vec::new();
    if let Some(messages) = get_truthy(data, "messages")? {
        for message in messages.try_iter()? {
            let message = message?;
            if message.is_instance_of::<PyDict>()
                && message.call_method1("get", ("role",))?.eq("user")?
            {
                texts.push(content_text(&message.call_method1("get", ("content",))?)?);
            }
        }
    }
    texts.push(content_text(&data.call_method1("get", ("prompt",))?)?);
    texts.retain(|text| !text.trim().is_empty());
    Ok(texts)
}
