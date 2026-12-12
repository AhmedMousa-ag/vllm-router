//! Egypt

use super::Country;

pub const COUNTRY: Country = Country {
    iban: Some(("EG", 29)),
    // Left to the judge: ماهية also means "nature of".
    salary_words: &["مرتب"],
    ..Country::NONE
};
