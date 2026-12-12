//! Sudan

use super::Country;

pub const COUNTRY: Country = Country {
    iban: Some(("SD", 18)),
    // Left to the judge: ماهية also means "nature of".
    salary_words: &["مرتب"],
    ..Country::NONE
};
