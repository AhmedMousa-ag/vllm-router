//! Libya

use super::Country;

pub const COUNTRY: Country = Country {
    iban: Some(("LY", 25)),
    // Not listed, it would refuse harmless messages: معاش also means pension.
    salary_words: &["مرتب"],
    ..Country::NONE
};
