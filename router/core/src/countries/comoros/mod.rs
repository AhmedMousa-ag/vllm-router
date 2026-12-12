//! Comoros

use super::{Country, ShortPhone};

pub const COUNTRY: Country = Country {
    // Not in the official IBAN registry, but its banks use this format.
    iban: Some(("KM", 27)),
    short_phone: Some(ShortPhone {
        prefixes: &["3", "4"],
        formats: &[&[3, 2, 2]],
    }),
    salary_words: &["mi?shahara"],
    ..Country::NONE
};
