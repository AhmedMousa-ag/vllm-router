//! Somalia

use super::Country;

pub const COUNTRY: Country = Country {
    iban: Some(("SO", 23)),
    salary_words: &[r"musha(?:ha{1,2}|a)r\p{L}*"],
    ..Country::NONE
};
