//! Morocco

use super::Country;

pub const COUNTRY: Country = Country {
    // Not in the official IBAN registry, but its banks use this format.
    iban: Some(("MA", 28)),
    // Not listed, it would refuse harmless messages: خلصة is also said of something that ran out.
    salary_words: &["صالير"],
    ..Country::NONE
};
