//! Masks phone numbers, IBANs and card numbers.
//!
//! The `regex` crate runs in linear time, so no input can make it hang. In exchange it has
//! no lookaround: conditions on the neighbouring characters are checked in code after a match.

use std::sync::LazyLock;

use pyo3::exceptions::PyRecursionError;
use pyo3::prelude::*;
use pyo3::types::{PyDict, PyList, PyString};
use regex::{Captures, Regex};

use crate::{countries, to_text};

/// Up to two separators between digits: spaces, dots, dashes, brackets, invisible characters.
const SEP: &str =
    r"[ \t\u{a0}\u{2009}\u{202f}\u{200b}-\u{200f}\u{2060}\u{feff}.\-\u{2010}-\u{2015}()]{0,2}";

/// `_` in a pattern stands for SEP.
fn pattern(p: &str) -> Regex {
    Regex::new(&p.replace('_', SEP)).expect("valid pattern")
}

// \d also matches Arabic-Indic and full-width digits. No Luhn check: a mistyped card is
// still sensitive. CARD has no upper length, so longer digit runs are masked too.
static IBAN: LazyLock<Regex> =
    LazyLock::new(|| pattern(r"[A-Za-z]{2}_\d{2}(?:_[A-Za-z0-9]){11,30}"));
// "extra" matches when the number goes on past 15 digits: then it is not a phone number.
static INTERNATIONAL_PHONE: LazyLock<Regex> =
    LazyLock::new(|| pattern(r"(?:\+|00)_\d(?:_\d){6,14}(?P<extra>_\d)?"));
static CARD: LazyLock<Regex> = LazyLock::new(|| pattern(r"\d(?:_\d){12,}"));
static LOCAL_PHONE: LazyLock<Regex> = LazyLock::new(|| pattern(r"\(?(?:\d(?:_\d){8,11}|\d{8})"));
/// Every grouping in countries/, with the same kind of separator throughout, so that a date
/// and a time ("26-12-15 10:30") are not read as one number.
static SHORT_PHONE: LazyLock<Regex> = LazyLock::new(|| {
    let mut formats: Vec<String> = countries::short_phones()
        .flat_map(|phone| phone.formats)
        .flat_map(|groups| {
            let groups: Vec<_> = groups.iter().map(|n| format!(r"\d{{{n}}}")).collect();
            [SPACES, DASHES].map(|separator| groups.join(separator))
        })
        .collect();
    formats.sort();
    formats.dedup();
    pattern(&formats.join("|"))
});
const SPACES: &str = r"[ \t\u{a0}\u{2009}\u{202f}\u{200b}-\u{200f}\u{2060}\u{feff}]{1,2}";
const DASHES: &str = r"[\-\u{2010}-\u{2015}]";
static DATE: LazyLock<Regex> = LazyLock::new(|| pattern(r"^\d{4}-\d\d-\d\d(?:\D|$)"));
static DIGIT: LazyLock<Regex> = LazyLock::new(|| pattern(r"^\d$"));

#[derive(Clone, Copy)]
enum Kind {
    Iban,
    Phone,
    Card,
}

const LABELS: [&str; 3] = ["IBAN", "PHONE", "CARD"];

/// How many values of each kind were masked, indexed by `Kind`.
type Counts = [usize; 3];

fn is_digit(c: char) -> bool {
    c.is_ascii_digit() || (!c.is_ascii() && DIGIT.is_match(c.encode_utf8(&mut [0; 4])))
}

/// Value of a letter or digit in base 36. Unicode keeps every script's digits together in
/// the order 0-9, so a digit's value is the number of digits right before it, modulo 10.
fn base36(c: char) -> u32 {
    c.to_digit(36).unwrap_or_else(|| {
        let before = (0..c as u32)
            .rev()
            .map_while(char::from_u32)
            .take_while(|&c| is_digit(c));
        before.count() as u32 % 10
    })
}

/// True if a number grouped like `text` exists in a country where numbers start like it does.
fn is_short_phone(text: &str) -> bool {
    let groups: Vec<&str> = text
        .split(|c| !is_digit(c))
        .filter(|group| !group.is_empty())
        .collect();
    let lengths: Vec<usize> = groups.iter().map(|group| group.chars().count()).collect();
    let digits: String = groups
        .concat()
        .chars()
        .filter_map(|c| char::from_digit(base36(c), 10))
        .collect();
    countries::short_phones().any(|phone| {
        phone.formats.contains(&lengths.as_slice())
            && phone.prefixes.iter().any(|p| digits.starts_with(p))
    })
}

/// Every country has one IBAN length. Without it, ordinary text passes the checksum by chance.
/// Arab countries are in countries/.
fn iban_length(country: &str) -> Option<usize> {
    Some(match country {
        "NO" => 15,
        "BE" => 16,
        "DK" | "FI" | "FK" | "FO" | "GL" | "NL" => 18,
        "MK" | "SI" => 19,
        "AT" | "BA" | "EE" | "KZ" | "LT" | "LU" | "MN" | "XK" => 20,
        "CH" | "HR" | "LI" | "LV" => 21,
        "BG" | "CR" | "DE" | "GB" | "GE" | "IE" | "ME" | "RS" | "VA" => 22,
        "GI" | "IL" => 23,
        "AD" | "CZ" | "ES" | "MD" | "PK" | "RO" | "SE" | "SK" | "VG" => 24,
        "PT" | "ST" => 25,
        "IS" | "TR" => 26,
        "BI" | "FR" | "GR" | "IT" | "MC" | "SM" => 27,
        "AL" | "AZ" | "BY" | "CY" | "DO" | "GT" | "HN" | "HU" | "NI" | "PL" | "SV" => 28,
        "BR" | "UA" => 29,
        "MU" => 30,
        "MT" | "SC" => 31,
        "LC" => 32,
        "RU" => 33,
        _ => return countries::iban_length(country),
    })
}

/// Bytes taken by the valid IBAN (mod-97 checksum) at the start of `candidate`, if there is one.
fn iban_end(candidate: &str) -> Option<usize> {
    let length = iban_length(&candidate[..2].to_ascii_uppercase())?;
    let (mut chars, mut end) = (Vec::with_capacity(length), 0);
    for (i, c) in candidate
        .char_indices()
        .filter(|(_, c)| c.is_alphanumeric())
        .take(length)
    {
        chars.push(c);
        end = i + c.len_utf8();
    }
    if chars.len() < length {
        return None;
    }
    chars.rotate_left(4);
    let remainder = chars.into_iter().map(base36).fold(0, |rest, value| {
        (rest * if value < 10 { 10 } else { 100 } + value) % 97
    });
    (remainder == 1).then_some(end)
}

/// Replaces matches of `regex` with `[KIND]`. `accept` gets the text before the match and the
/// match, and returns how many bytes to mask, or None to try again from the next character.
fn mask(
    text: &mut String,
    regex: &Regex,
    kind: Kind,
    counts: &mut Counts,
    accept: impl Fn(&str, &Captures) -> Option<usize>,
) {
    let (mut out, mut copied, mut pos) = (String::new(), 0, 0);
    while let Some(found) = regex.captures_at(text, pos) {
        let start = found.get_match().start();
        if let Some(length) = accept(&text[copied..start], &found) {
            out.push_str(&text[copied..start]);
            out.push_str(&format!("[{}]", LABELS[kind as usize]));
            counts[kind as usize] += 1;
            copied = start + length;
            pos = copied;
        } else {
            pos = start + text[start..].chars().next().map_or(1, char::len_utf8);
        }
    }
    if copied > 0 {
        out.push_str(&text[copied..]);
        *text = out;
    }
}

/// The masked text, or None if there was nothing to mask.
fn redact_text(text: &str, counts: &mut Counts) -> Option<String> {
    // Every pattern needs digits; most strings have none.
    if !text.bytes().any(|b| b.is_ascii_digit() || !b.is_ascii()) {
        return None;
    }
    let before = *counts;
    let mut text = text.to_owned();
    let after_digit = |before: &str| before.chars().next_back().is_some_and(is_digit);

    mask(&mut text, &IBAN, Kind::Iban, counts, |before, m| {
        if before.ends_with(|c: char| c.is_ascii_alphanumeric()) {
            return None;
        }
        iban_end(&m[0])
    });
    mask(
        &mut text,
        &INTERNATIONAL_PHONE,
        Kind::Phone,
        counts,
        |before, m| {
            let inside_number = m[0].starts_with('0') && after_digit(before);
            (!inside_number && m.name("extra").is_none()).then_some(m[0].len())
        },
    );
    mask(&mut text, &CARD, Kind::Card, counts, |before, m| {
        (!after_digit(before)).then_some(m[0].len())
    });
    // After CARD no run has more than 12 digits, so a match always ends at the end of its run.
    let rest = text.clone();
    mask(&mut text, &LOCAL_PHONE, Kind::Phone, counts, |before, m| {
        let start = m.get_match().start();
        let next = rest[m.get_match().end()..].chars().next();
        let rejected =
            after_digit(before) || next.is_some_and(is_digit) || DATE.is_match(&rest[start..]);
        (!rejected).then_some(m[0].len())
    });
    let rest = text.clone();
    mask(&mut text, &SHORT_PHONE, Kind::Phone, counts, |before, m| {
        let next = rest[m.get_match().end()..].chars().next();
        let inside_number = after_digit(before) || next.is_some_and(is_digit);
        (!inside_number && is_short_phone(&m[0])).then_some(m[0].len())
    });
    (*counts != before).then_some(text)
}

/// Returns the masked text and how many values of each type were masked.
#[pyfunction]
pub fn redact<'py>(
    text: &Bound<'py, PyString>,
) -> PyResult<(Bound<'py, PyAny>, Bound<'py, PyDict>)> {
    let counts = PyDict::new(text.py());
    Ok((redact_tree(text, &counts)?, counts))
}

/// Set by LiteLLM or opaque IDs: never part of a prompt.
fn is_skipped(key: &str) -> bool {
    matches!(
        key,
        "model" | "metadata" | "proxy_server_request" | "secret_fields" | "id" | "tool_call_id"
    ) || key.starts_with("litellm_")
}

/// Deeper requests are refused: unbounded recursion would crash the whole process.
const MAX_DEPTH: usize = 200;

fn walk<'py>(
    value: &Bound<'py, PyAny>,
    counts: &mut Counts,
    depth: usize,
) -> PyResult<Bound<'py, PyAny>> {
    if depth > MAX_DEPTH {
        return Err(PyRecursionError::new_err("request is nested too deeply"));
    }
    let py = value.py();
    if let Ok(text) = value.cast::<PyString>() {
        return Ok(match redact_text(&text.to_string_lossy(), counts) {
            Some(masked) => PyString::new(py, &masked).into_any(),
            None => value.clone(),
        });
    }
    if let Ok(list) = value.cast::<PyList>() {
        let out = PyList::empty(py);
        for item in list {
            out.append(walk(&item, counts, depth + 1)?)?;
        }
        return Ok(out.into_any());
    }
    if let Ok(dict) = value.cast::<PyDict>() {
        let out = PyDict::new(py);
        for (key, item) in dict {
            let item = if is_skipped(&to_text(&key)?) {
                item
            } else {
                walk(&item, counts, depth + 1)?
            };
            out.set_item(key, item)?;
        }
        return Ok(out.into_any());
    }
    Ok(value.clone())
}

/// Masks every string in a JSON-like value; adds what it masked to counts.
#[pyfunction]
pub fn redact_tree<'py>(
    value: &Bound<'py, PyAny>,
    counts: &Bound<'py, PyDict>,
) -> PyResult<Bound<'py, PyAny>> {
    let mut found = Counts::default();
    let masked = walk(value, &mut found, 0)?;
    for (label, n) in LABELS.into_iter().zip(found).filter(|&(_, n)| n > 0) {
        let so_far: usize = counts.get_item(label)?.map_or(Ok(0), |v| v.extract())?;
        counts.set_item(label, so_far + n)?;
    }
    Ok(masked)
}
