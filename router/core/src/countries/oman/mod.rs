//! Oman

use super::{Country, ShortPhone};

pub const COUNTRY: Country = Country {
    iban: Some(("OM", 23)),
    short_phone: Some(ShortPhone {
        prefixes: &["7", "9"],
        formats: &[&[4, 4]],
    }),
    ..Country::NONE
};
