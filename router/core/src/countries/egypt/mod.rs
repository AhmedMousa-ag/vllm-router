//! Egypt

use super::Country;

pub const COUNTRY: Country = Country {
    iban: Some(("EG", 29)),
    // Not listed, it would refuse harmless messages: ماهية also means "nature of".
    salary_words: &["مرتب"],
    ..Country::NONE
};
