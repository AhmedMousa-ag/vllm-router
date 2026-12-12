//! Qatar

use super::{Country, ShortPhone};

pub const COUNTRY: Country = Country {
    iban: Some(("QA", 29)),
    short_phone: Some(ShortPhone {
        prefixes: &["3", "5", "6", "7"],
        formats: &[&[4, 4]],
    }),
    ..Country::NONE
};
