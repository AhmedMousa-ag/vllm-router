//! Mauritania

use super::{Country, ShortPhone};

pub const COUNTRY: Country = Country {
    iban: Some(("MR", 27)),
    short_phone: Some(ShortPhone {
        prefixes: &["2", "3", "4"],
        formats: &[&[2, 2, 2, 2]],
    }),
    ..Country::NONE
};
