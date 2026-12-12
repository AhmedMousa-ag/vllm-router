//! Libya

use super::Country;

pub const COUNTRY: Country = Country {
    iban: Some(("LY", 25)),
    // Left to the judge: معاش also means pension.
    salary_words: &["مرتب"],
    ..Country::NONE
};
