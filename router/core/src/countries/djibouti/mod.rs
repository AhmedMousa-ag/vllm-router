//! Djibouti

use super::{Country, ShortPhone};

pub const COUNTRY: Country = Country {
    iban: Some(("DJ", 27)),
    short_phone: Some(ShortPhone {
        prefixes: &["77"],
        formats: &[&[2, 2, 2, 2]],
    }),
    salary_words: &[r"musha(?:ha{1,2}|a)r\p{L}*"],
    ..Country::NONE
};
