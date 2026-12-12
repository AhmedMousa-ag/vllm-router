//! Bahrain

use super::{Country, ShortPhone};

pub const COUNTRY: Country = Country {
    iban: Some(("BH", 22)),
    short_phone: Some(ShortPhone {
        prefixes: &["3", "6"],
        formats: &[&[4, 4]],
    }),
    ..Country::NONE
};
